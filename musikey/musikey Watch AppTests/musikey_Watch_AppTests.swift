import Foundation
import Testing
@testable import musikey_Watch_App

/// Feeds synthetic chord progressions (notes plus two overtones) through the real
/// analyzer and checks the detected key. No microphone needed.
struct KeyDetectionTests {
    let sampleRate = 44_100.0

    func hz(_ midi: Int) -> Double { 440 * pow(2, Double(midi - 69) / 12) }

    func synthesize(_ progression: [[Int]], secondsPerChord: Double = 3, transpose: Int = 0) -> [Float] {
        var out: [Float] = []
        let count = Int(secondsPerChord * sampleRate)
        for chord in progression {
            var block = [Double](repeating: 0, count: count)
            for midi in chord {
                let f0 = hz(midi + transpose)
                for (harmonic, amplitude) in [(1.0, 1.0), (2.0, 0.5), (3.0, 0.25)] {
                    for i in 0..<count {
                        block[i] += amplitude * sin(2 * Double.pi * f0 * harmonic * Double(i) / sampleRate)
                    }
                }
            }
            let scale = 1.0 / Double(chord.count * 2)
            out.append(contentsOf: block.map { Float($0 * scale) })
        }
        return out
    }

    func detect(_ samples: [Float]) -> KeyCandidate? {
        let analyzer = ChromaAnalyzer(sampleRate: sampleRate)
        analyzer.process(samples)
        return KeyDetector.estimate(histogram: analyzer.histogram)?.best
    }

    // C F G C
    let cMajor: [[Int]] = [[48, 60, 64, 67], [53, 65, 69, 72], [55, 67, 71, 74], [48, 60, 64, 67]]
    // Am Dm E Am (the E chord has G#, the harmonic-minor leading tone)
    let aMinor: [[Int]] = [[45, 57, 60, 64], [50, 62, 65, 69], [52, 64, 68, 71], [45, 57, 60, 64]]

    @Test func cMajorIsDetected() {
        let key = detect(synthesize(cMajor))
        #expect(key?.tonic == 0 && key?.mode == .major)
    }

    @Test func transpositionShiftsTheTonic() {
        let key = detect(synthesize(cMajor, transpose: 3))      // C major up 3 semitones = E-flat major
        #expect(key?.tonic == 3 && key?.mode == .major)
    }

    @Test func aMinorIsDetected() {
        let key = detect(synthesize(aMinor))
        #expect(key?.tonic == 9 && key?.mode == .minor)
    }

    @Test func silenceGivesNoEstimate() {
        let analyzer = ChromaAnalyzer(sampleRate: sampleRate)
        analyzer.process([Float](repeating: 0, count: 44_100))
        #expect(analyzer.frameCount == 0)
        #expect(KeyDetector.estimate(histogram: analyzer.histogram) == nil)
    }
}
