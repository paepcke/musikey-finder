import Foundation

nonisolated enum KeyMode: String, Sendable {
    case major, minor
}

nonisolated struct KeyCandidate: Equatable, Sendable {
    let tonic: Int          // pitch class, 0 = C ... 11 = B
    let mode: KeyMode
    let score: Double       // Pearson correlation with the key profile, -1...1

    var name: String {
        let names = mode == .major ? KeyDetector.majorNames : KeyDetector.minorNames
        return "\(names[tonic]) \(mode.rawValue)"
    }
}

nonisolated struct KeyEstimate: Sendable {
    /// All 24 candidate keys, best first.
    let ranked: [KeyCandidate]
    /// The 12-bin pitch-class histogram this estimate was computed from (not normalized).
    let histogram: [Double]
    var best: KeyCandidate { ranked[0] }
    var runnerUp: KeyCandidate { ranked[1] }
    /// How far the winner leads the runner-up. Small = ambiguous (often relative major/minor).
    var margin: Double { best.score - runnerUp.score }
}

/// Matches a 12-bin pitch-class histogram against the 24 Krumhansl-Kessler key profiles.
nonisolated enum KeyDetector {
    // Krumhansl & Kessler (1982) probe-tone profiles, indexed from the tonic.
    static let majorProfile: [Double] = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
    static let minorProfile: [Double] = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

    // Spelling chosen to minimize accidentals.
    static let majorNames = ["C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"]
    static let minorNames = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "G♯", "A", "B♭", "B"]

    static func estimate(histogram: [Double]) -> KeyEstimate? {
        guard histogram.count == 12 else { return nil }
        var candidates: [KeyCandidate] = []
        for mode in [KeyMode.major, .minor] {
            let profile = mode == .major ? majorProfile : minorProfile
            for tonic in 0..<12 {
                // Transposing the key up by `tonic` semitones = rotating the profile.
                let rotated = (0..<12).map { profile[($0 - tonic + 12) % 12] }
                guard let r = pearson(histogram, rotated) else { return nil }
                candidates.append(KeyCandidate(tonic: tonic, mode: mode, score: r))
            }
        }
        candidates.sort { $0.score > $1.score }
        return KeyEstimate(ranked: candidates, histogram: histogram)
    }

    private static func pearson(_ a: [Double], _ b: [Double]) -> Double? {
        let n = Double(a.count)
        let ma = a.reduce(0, +) / n
        let mb = b.reduce(0, +) / n
        var num = 0.0, da = 0.0, db = 0.0
        for i in a.indices {
            let x = a[i] - ma, y = b[i] - mb
            num += x * y; da += x * x; db += y * y
        }
        guard da > 1e-12, db > 1e-12 else { return nil }
        return num / (da * db).squareRoot()
    }
}
