import Accelerate
import Foundation

/// The three 12-bin pitch-class histograms the key model reads (each sums the per-frame, sum-to-1 chroma vectors).
nonisolated struct ChromaFeatures: Equatable, Sendable {
    /// FFT bins 100-800 Hz, each folded onto its nearest semitone.
    let app: [Double]
    /// Like `app`, but a bin's energy also counts, with less weight, for the pitch class one octave and one octave plus a
    /// fifth below it (so overtones of a bass note vote for the note itself).
    let harmonic: [Double]
    /// Like `app`, but only local spectral maxima count (drum and reverb noise between the partials is ignored).
    let peak: [Double]
}

/// Turns a stream of mono PCM samples into running 12-bin pitch-class histograms.
///
/// Pipeline per frame:  window -> real FFT -> magnitude per bin -> fold each bin
/// onto its pitch class (octaves collapsed) in three ways (see `ChromaFeatures`) -> normalize each -> add to its histogram.
///
/// `nonisolated` so it can run on a background queue even though the project
/// defaults to main-actor isolation. Not thread-safe: use from one queue only.
nonisolated final class ChromaAnalyzer {
    /// Harmonic credit: a bin at f also votes for the pitch class of f/2 and f/3 with these weights (k = 1, 2, 3),
    /// for bins up to `harmonicLimit` Hz, provided f/k lies in the analysis band.
    static let harmonicWeights: [Double] = [1.0, 0.5, 1.0 / 3.0]
    static let harmonicLimit = 2400.0

    let sampleRate: Double
    let frameSize: Int
    let hopSize: Int
    let minRMS: Float
    /// Each bin contributes |X|^magnitudeExponent (1 = plain magnitude; >1 favors strong partials).
    let magnitudeExponent: Double

    private let log2n: vDSP_Length
    private let fftSetup: FFTSetup
    private let window: [Float]
    /// For FFT bin k: pitch class 0...11 (0 = C), or -1 if the bin is outside the analysis band.
    private let binToPitchClass: [Int]
    /// The FFT bins inside the analysis band.
    private let bandBins: [Int]
    /// Harmonic credit entries: FFT bin, pitch class it votes for, weight.
    private let harmonicBin: [Int]
    private let harmonicPitchClass: [Int]
    private let harmonicWeight: [Double]
    /// Magnitudes are needed only below this bin (the harmonic limit).
    private let magnitudeLimit: Int
    private var pending: [Float] = []

    /// Sum over all analyzed frames; each frame contributes a chroma vector that sums to 1.
    private(set) var histogram = [Double](repeating: 0, count: 12)
    private(set) var harmonicHistogram = [Double](repeating: 0, count: 12)
    private(set) var peakHistogram = [Double](repeating: 0, count: 12)
    private(set) var frameCount = 0

    var features: ChromaFeatures {
        ChromaFeatures(app: histogram, harmonic: harmonicHistogram, peak: peakHistogram)
    }

    /// - Parameters:
    ///   - tuningCents: how many cents the recording is sharp of A=440 (0 for now; tuning estimation comes later).
    ///   - minFrequency/maxFrequency: analysis band. Below ~100 Hz the bins are too coarse to separate semitones;
    ///     above ~800 Hz overtones add more noise than information (GTZAN sweep, 2026-12-16).
    ///   - magnitudeExponent: 1.5 beat 1.0 on the GTZAN dev and validation splits; compressing (<1) was much worse.
    init(sampleRate: Double,
         tuningCents: Double = 0,
         minFrequency: Double = 100,
         maxFrequency: Double = 800,
         minRMS: Float = 0.002,
         magnitudeExponent: Double = 1.5) {
        let n = sampleRate >= 32_000 ? 16_384 : 8_192     // ~0.37 s at 44.1 kHz, ~3 Hz bins
        let log2n = vDSP_Length(n.trailingZeroBitCount)
        guard let setup = vDSP_create_fftsetup(log2n, FFTRadix(kFFTRadix2)) else {
            fatalError("Could not create FFT setup")
        }
        self.sampleRate = sampleRate
        self.frameSize = n
        self.hopSize = n / 2
        self.minRMS = minRMS
        self.magnitudeExponent = magnitudeExponent
        self.log2n = log2n
        self.fftSetup = setup
        self.window = (0..<n).map { Float(0.5 - 0.5 * cos(2 * Double.pi * Double($0) / Double(n))) }

        func pitchClass(_ f: Double) -> Int {
            let midi = 69 + 12 * log2(f / 440) - tuningCents / 100
            return ((Int(midi.rounded()) % 12) + 12) % 12     // MIDI note number mod 12: C = 0
        }

        let half = n / 2
        var map = [Int](repeating: -1, count: half)
        var band: [Int] = []
        for k in 1..<half {
            let f = Double(k) * sampleRate / Double(n)
            guard f >= minFrequency, f <= maxFrequency else { continue }
            map[k] = pitchClass(f)
            band.append(k)
        }
        self.binToPitchClass = map
        self.bandBins = band

        var hBin: [Int] = [], hPc: [Int] = [], hW: [Double] = []
        for (index, weight) in Self.harmonicWeights.enumerated() {
            let divisor = Double(index + 1)
            for k in 1..<half {
                let f = Double(k) * sampleRate / Double(n)
                let fundamental = f / divisor
                guard f <= Self.harmonicLimit, fundamental >= minFrequency, fundamental <= maxFrequency else { continue }
                hBin.append(k)
                hPc.append(pitchClass(fundamental))
                hW.append(weight)
            }
        }
        self.harmonicBin = hBin
        self.harmonicPitchClass = hPc
        self.harmonicWeight = hW
        self.magnitudeLimit = min(half, (hBin.max() ?? 0) + 2)
    }

    deinit { vDSP_destroy_fftsetup(fftSetup) }

    /// Feed any number of samples; complete frames are analyzed (50% overlap).
    func process(_ samples: [Float]) {
        pending.append(contentsOf: samples)
        while pending.count >= frameSize {
            analyze(frame: Array(pending[0..<frameSize]))
            pending.removeFirst(hopSize)
        }
    }

    private func analyze(frame: [Float]) {
        guard vDSP.rootMeanSquare(frame) >= minRMS else { return }   // skip silence

        let n = frameSize
        let half = n / 2
        var windowed = [Float](repeating: 0, count: n)
        vDSP.multiply(frame, window, result: &windowed)

        var real = [Float](repeating: 0, count: half)
        var imag = [Float](repeating: 0, count: half)
        var power = [Float](repeating: 0, count: half)

        real.withUnsafeMutableBufferPointer { rp in
            imag.withUnsafeMutableBufferPointer { ip in
                var split = DSPSplitComplex(realp: rp.baseAddress!, imagp: ip.baseAddress!)
                windowed.withUnsafeBufferPointer { wp in
                    wp.baseAddress!.withMemoryRebound(to: DSPComplex.self, capacity: half) { cp in
                        vDSP_ctoz(cp, 2, &split, 1, vDSP_Length(half))     // pack real data for the real FFT
                    }
                }
                vDSP_fft_zrip(fftSetup, &split, 1, log2n, FFTDirection(kFFTDirection_Forward))
                vDSP_zvmags(&split, 1, &power, 1, vDSP_Length(half))        // |X[k]|^2
            }
        }

        // |X|^exponent for every bin we use. (Bin 0 packs DC+Nyquist; we start at k = 1.)
        var magnitude = [Double](repeating: 0, count: magnitudeLimit)
        for k in 1..<magnitudeLimit {
            magnitude[k] = pow(Double(power[k]), magnitudeExponent / 2)
        }

        var app = [Double](repeating: 0, count: 12)
        var peak = [Double](repeating: 0, count: 12)
        for k in bandBins {
            let pc = binToPitchClass[k]
            app[pc] += magnitude[k]
            if power[k] > power[k - 1] && power[k] >= power[k + 1] { peak[pc] += magnitude[k] }
        }
        var harmonic = [Double](repeating: 0, count: 12)
        for i in harmonicBin.indices {
            harmonic[harmonicPitchClass[i]] += magnitude[harmonicBin[i]] * harmonicWeight[i]
        }

        let appTotal = app.reduce(0, +)
        guard appTotal > 0 else { return }
        for pc in 0..<12 { histogram[pc] += app[pc] / appTotal }       // every frame counts equally
        let harmonicTotal = harmonic.reduce(0, +)
        if harmonicTotal > 0 { for pc in 0..<12 { harmonicHistogram[pc] += harmonic[pc] / harmonicTotal } }
        let peakTotal = peak.reduce(0, +)
        if peakTotal > 0 { for pc in 0..<12 { peakHistogram[pc] += peak[pc] / peakTotal } }
        frameCount += 1
    }
}
