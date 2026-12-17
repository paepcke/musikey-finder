import Foundation

nonisolated enum KeyMode: String, Sendable {
    case major, minor
}

nonisolated struct KeyCandidate: Equatable, Sendable {
    let tonic: Int          // pitch class, 0 = C ... 11 = B
    let mode: KeyMode
    /// In `KeyEstimate.ranked`: the learned model's probability for this key, 0...1.
    /// In a `ProfileVote`: that one profile set's own Pearson correlation, -1...1.
    let score: Double

    var name: String {
        let names = mode == .major ? KeyDetector.majorNames : KeyDetector.minorNames
        return "\(names[tonic]) \(mode.rawValue)"
    }

    func isSameKey(as other: KeyCandidate) -> Bool {
        tonic == other.tonic && mode == other.mode
    }
}

/// A key profile set: how much each pitch class is expected to be used in a major / minor key,
/// indexed from the tonic.
nonisolated struct ProfileSet: Sendable {
    let name: String
    let major: [Double]
    let minor: [Double]
}

/// The winner under one profile set alone.
nonisolated struct ProfileVote: Sendable {
    let profileName: String
    let best: KeyCandidate
}

nonisolated struct KeyEstimate: Sendable {
    /// All 24 candidate keys, best first, scored by the learned model's probability.
    let ranked: [KeyCandidate]
    /// Each symbolic profile set's own winner (by Pearson correlation); informational.
    let votes: [ProfileVote]
    /// The 12-bin pitch-class histogram this estimate was computed from (not normalized).
    let histogram: [Double]

    var best: KeyCandidate { ranked[0] }
    var runnerUp: KeyCandidate { ranked[1] }
    /// How far the winner leads the runner-up. Small = ambiguous (often relative major/minor).
    var margin: Double { best.score - runnerUp.score }
    /// How many profile sets picked the consensus key as their own winner.
    var agreement: Int { votes.filter { $0.best.isSameKey(as: best) }.count }
    /// Confident only if the learned model gives the winning key enough probability. Otherwise: "unsure".
    var isConfident: Bool { best.score >= KeyDetector.minProbability }
}

/// Matches a 12-bin pitch-class histogram against several published key-profile sets and takes
/// the consensus (highest mean correlation). One profile set alone can be misled: the
/// Krumhansl-Kessler profile weights the fifth heavily and reads some pieces a fifth too high.
nonisolated enum KeyDetector {
    /// Probability above which the winning key counts as confident (cross-validated on GTZAN dev: about 73% of
    /// such reports name the exact key, versus about 40% below it).
    static let minProbability = 0.4

    /// Learned key model: softmax regression on pitch-class histograms of GTZAN recordings (tools/learn_profiles.py,
    /// trained on the dev and validation splits, 2026-12-16). One weight vector per mode, tonic-aligned:
    ///   logit(key) = w[mode] . (12 * rotate(h / sum(h), by tonic) - 1) + bias[mode],  probability = softmax over 24 keys.
    static let learnedMajor: [Double] = [2.445838, -1.436349, 0.414951, -0.835345, 1.278593, -0.109106, -1.544688, 2.049036, -0.812698, 0.467317, -2.049305, 0.131755]
    static let learnedMinor: [Double] = [2.259801, -0.814771, -0.593309, 1.218888, -0.572937, -0.060725, -0.556533, 1.816734, -0.938750, -1.151452, -0.056077, -0.550868]
    static let learnedBiasMajor = -0.608394
    static let learnedBiasMinor = 0.608394

    /// Probability of each of the 24 keys (ids 0...11 major, 12...23 minor); nil for an empty histogram.
    static func probabilities(histogram: [Double]) -> [Double]? {
        let total = histogram.reduce(0, +)
        guard histogram.count == 12, total > 0 else { return nil }
        let x = histogram.map { $0 / total * 12 - 1 }
        var logits = [Double](repeating: 0, count: 24)
        for id in 0..<24 {
            let tonic = id % 12
            let w = id < 12 ? learnedMajor : learnedMinor
            var sum = id < 12 ? learnedBiasMajor : learnedBiasMinor
            for f in 0..<12 { sum += w[f] * x[(f + tonic) % 12] }
            logits[id] = sum
        }
        let top = logits.max()!
        let exps = logits.map { exp($0 - top) }
        let z = exps.reduce(0, +)
        return exps.map { $0 / z }
    }

    // Values checked against music21's analysis/discrete.py (which cites the Humdrum `keycor` manual,
    // https://extras.humdrum.org/man/keycor/). Documented biases: Krumhansl-Kessler tends to pick the
    // dominant as tonic, Aarden-Essen the subdominant, Temperley/Kostka-Payne the relative major for
    // minor keys. music21 notes that the origin of the Aarden-Essen MINOR weights is unknown.
    //
    // Krumhansl & Kessler (1982) probe-tone ratings.
    static let krumhanslKessler = ProfileSet(
        name: "krumhansl",
        major: [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
        minor: [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

    // Temperley's Bayesian profiles from the Kostka-Payne corpus (Temperley 2007, Music and Probability, Table 6.1).
    static let temperley = ProfileSet(
        name: "temperley",
        major: [0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400],
        minor: [0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330])

    // Aarden-Essen, derived from the Essen folk-song collection (Aarden 2003).
    static let aardenEssen = ProfileSet(
        name: "aarden",
        major: [17.7661, 0.145624, 14.9265, 0.160186, 19.8049, 11.3587, 0.291248, 22.062, 0.145624, 8.15494, 0.232998, 4.95122],
        minor: [18.2648, 0.737619, 14.0499, 16.8599, 0.702494, 14.4362, 0.702494, 18.6161, 4.56621, 1.93186, 7.37619, 1.75623])

    static let profileSets = [krumhanslKessler, temperley, aardenEssen]

    /// The Krumhansl-Kessler profiles (kept for tests and experiments).
    static var majorProfile: [Double] { krumhanslKessler.major }
    static var minorProfile: [Double] { krumhanslKessler.minor }

    // Spelling chosen to minimize accidentals.
    static let majorNames = ["C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"]
    static let minorNames = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "G♯", "A", "B♭", "B"]

    static func estimate(histogram: [Double],
                         profileSets: [ProfileSet] = KeyDetector.profileSets) -> KeyEstimate? {
        guard histogram.count == 12, !profileSets.isEmpty else { return nil }

        var votes: [ProfileVote] = []
        for set in profileSets {
            var scores = [Double](repeating: 0, count: 24)
            for id in 0..<24 {
                let tonic = id % 12
                let profile = id < 12 ? set.major : set.minor
                // Transposing the key up by `tonic` semitones = rotating the profile.
                let rotated = (0..<12).map { profile[($0 - tonic + 12) % 12] }
                guard let r = pearson(histogram, rotated) else { return nil }
                scores[id] = r
            }
            let bestId = scores.indices.max { scores[$0] < scores[$1] }!
            votes.append(ProfileVote(profileName: set.name,
                                     best: candidate(id: bestId, score: scores[bestId])))
        }

        guard let probs = probabilities(histogram: histogram) else { return nil }
        let ranked = (0..<24)
            .map { candidate(id: $0, score: probs[$0]) }
            .sorted { $0.score > $1.score }
        return KeyEstimate(ranked: ranked, votes: votes, histogram: histogram)
    }

    private static func candidate(id: Int, score: Double) -> KeyCandidate {
        KeyCandidate(tonic: id % 12, mode: id < 12 ? .major : .minor, score: score)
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
