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

    // MARK: session log

    /// A histogram shaped exactly like the Krumhansl-Kessler profile of the given key.
    func profileHistogram(tonic: Int, mode: KeyMode) -> [Double] {
        let profile = mode == .major ? KeyDetector.majorProfile : KeyDetector.minorProfile
        return (0..<12).map { profile[($0 - tonic + 12) % 12] }
    }

    @Test func sessionLogSummarizesWavering() throws {
        let log = SessionLog(directory: nil)
        let cMajor = try #require(KeyDetector.estimate(histogram: profileHistogram(tonic: 0, mode: .major)))
        let aMinor = try #require(KeyDetector.estimate(histogram: profileHistogram(tonic: 9, mode: .minor)))
        log.record(seconds: 1, estimate: cMajor)
        log.record(seconds: 2, estimate: aMinor)
        log.record(seconds: 3, estimate: cMajor)
        log.record(seconds: 4, estimate: cMajor)
        let lines = log.finish()
        #expect(lines.first == "C major 75%")
        #expect(lines.contains("A minor 25%"))
        #expect(log.switches == 2)
    }

    // MARK: regression tests from real recordings (final histograms of logged sessions, tools/data/)

    /// Fauré, Cantique de Jean Racine (D-flat major). Krumhansl alone says A-flat major (the dominant);
    /// Temperley and Aarden-Essen say D-flat major, and the vote must side with them.
    @Test func faureHistogramVotesForDFlatMajor() throws {
        let histogram: [Double] = [0.1063, 0.0840, 0.0451, 0.0698, 0.0315, 0.1183, 0.1066, 0.0514, 0.2148, 0.0604, 0.0686, 0.0430]
        let estimate = try #require(KeyDetector.estimate(histogram: histogram))
        #expect(estimate.best.tonic == 1 && estimate.best.mode == .major)
        #expect(estimate.isConfident)
        #expect(estimate.agreement == 2)
    }

    /// Wayfaring Stranger (A minor): the three symbolic profile sets disagree (only one agrees with the learned
    /// model), but the learned model names A minor. Its probability is near the confidence threshold, so we do
    /// not assert on `isConfident`.
    @Test func wayfaringStrangerIsAMinor() throws {
        let histogram: [Double] = [0.0702, 0.0383, 0.1216, 0.0867, 0.0918, 0.0443, 0.0650, 0.0648, 0.0951, 0.1935, 0.0571, 0.0715]
        let estimate = try #require(KeyDetector.estimate(histogram: histogram))
        #expect(estimate.best.tonic == 9 && estimate.best.mode == .minor)
        #expect(estimate.agreement == 1)
    }

    /// Sixteen Tons: a nearly flat histogram, so there is no trustworthy answer.
    @Test func sixteenTonsIsUnsure() throws {
        let histogram: [Double] = [0.0741, 0.0590, 0.0815, 0.0711, 0.0524, 0.0572, 0.1141, 0.0975, 0.1095, 0.0802, 0.0969, 0.1066]
        let estimate = try #require(KeyDetector.estimate(histogram: histogram))
        #expect(!estimate.isConfident)
        #expect(estimate.best.score < KeyDetector.minProbability)
    }
}
