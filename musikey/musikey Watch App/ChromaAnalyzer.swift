import Accelerate
import Foundation

/// Turns a stream of mono PCM samples into a running 12-bin pitch-class histogram.
///
/// Pipeline per frame:  window -> real FFT -> magnitude per bin -> fold each bin
/// onto its pitch class (octaves collapsed) -> normalize -> add to the histogram.
///
/// `nonisolated` so it can run on a background queue even though the project
/// defaults to main-actor isolation. Not thread-safe: use from one queue only.
nonisolated final class ChromaAnalyzer {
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
    private var pending: [Float] = []

    /// Sum over all analyzed frames; each frame contributes a chroma vector that sums to 1.
    private(set) var histogram = [Double](repeating: 0, count: 12)
    private(set) var frameCount = 0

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

        var map = [Int](repeating: -1, count: n / 2)
        for k in 1..<(n / 2) {
            let f = Double(k) * sampleRate / Double(n)
            guard f >= minFrequency, f <= maxFrequency else { continue }
            let midi = 69 + 12 * log2(f / 440) - tuningCents / 100
            map[k] = ((Int(midi.rounded()) % 12) + 12) % 12     // MIDI note number mod 12: C = 0
        }
        self.binToPitchClass = map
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

        // Fold bins onto pitch classes. (Bin 0 packs DC+Nyquist; we start at k = 1.)
        var chroma = [Double](repeating: 0, count: 12)
        for k in 1..<half {
            let pc = binToPitchClass[k]
            if pc >= 0 { chroma[pc] += pow(Double(power[k]), magnitudeExponent / 2) }     // |X|^exponent
        }
        let total = chroma.reduce(0, +)
        guard total > 0 else { return }
        for pc in 0..<12 { histogram[pc] += chroma[pc] / total }       // every frame counts equally
        frameCount += 1
    }
}
