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
    /// The 12-bin app histogram this estimate's votes were computed from (not normalized).
    let histogram: [Double]
    /// All three histograms the learned model read.
    let features: ChromaFeatures

    var best: KeyCandidate { ranked[0] }
    var runnerUp: KeyCandidate { ranked[1] }
    /// How far the winner leads the runner-up. Small = ambiguous (often relative major/minor).
    var margin: Double { best.score - runnerUp.score }
    /// How many profile sets picked the consensus key as their own winner.
    var agreement: Int { votes.filter { $0.best.isSameKey(as: best) }.count }
    /// Confident only if the learned model gives the winning key enough probability. Otherwise: "unsure".
    var isConfident: Bool { best.score >= KeyDetector.minProbability }
}

/// Finds the key from pitch-class histograms with a learned model, and also lists what several published
/// key-profile sets would say (their "votes", shown for information). One profile set alone can be misled: the
/// Krumhansl-Kessler profile weights the fifth heavily and reads some pieces a fifth too high.
nonisolated enum KeyDetector {
    /// Probability above which the winning key counts as confident. Out-of-fold on 5149 GTZAN and FMAK tracks: 76% of
    /// answers reach it, and 62% of those name the exact key (31% of the rest do).
    static let minProbability = 0.4

    /// The learned key model (tools/final_mlp.py, weights in LearnedModel.swift): a tonic-tied softmax over the 24 keys whose
    /// score is a linear term plus 16 tanh hidden units, reading the app, harmonic and peak histograms (36 numbers per key).
    ///
    /// Probability of each of the 24 keys (ids 0...11 major, 12...23 minor); nil unless all three histograms have energy.
    static func probabilities(features: ChromaFeatures) -> [Double]? {
        var x: [[Double]] = []
        for histogram in [features.app, features.harmonic, features.peak] {
            let total = histogram.reduce(0, +)
            guard histogram.count == 12, total > 0 else { return nil }
            x.append(histogram.map { $0 / total * 12 - 1 })
        }
        let inputs = LearnedModel.inputs, hidden = LearnedModel.hidden
        var a = [Double](repeating: 0, count: inputs)
        var logits = [Double](repeating: 0, count: 24)
        for id in 0..<24 {
            let tonic = id % 12
            let mode = id < 12 ? 0 : 1
            for channel in 0..<3 {
                for f in 0..<12 { a[channel * 12 + f] = x[channel][(f + tonic) % 12] }
            }
            var logit = LearnedModel.b[mode]
            for i in 0..<inputs { logit += LearnedModel.w[mode * inputs + i] * a[i] }
            for j in 0..<hidden {
                let row = (mode * hidden + j) * inputs
                var z = LearnedModel.c[mode * hidden + j]
                for i in 0..<inputs { z += LearnedModel.u[row + i] * a[i] }
                logit += LearnedModel.v[mode * hidden + j] * tanh(z)
            }
            logits[id] = logit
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

    /// The estimate the app reports: the learned model's probabilities decide; the profile sets only vote (informational).
    static func estimate(features: ChromaFeatures,
                         profileSets: [ProfileSet] = KeyDetector.profileSets) -> KeyEstimate? {
        let histogram = features.app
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

        guard let probs = probabilities(features: features) else { return nil }
        let ranked = (0..<24)
            .map { candidate(id: $0, score: probs[$0]) }
            .sorted { $0.score > $1.score }
        return KeyEstimate(ranked: ranked, votes: votes, histogram: histogram, features: features)
    }

    /// For recorded sessions that only logged the app histogram (and tests): that one histogram stands in for all three.
    static func estimate(histogram: [Double],
                         profileSets: [ProfileSet] = KeyDetector.profileSets) -> KeyEstimate? {
        estimate(features: ChromaFeatures(app: histogram, harmonic: histogram, peak: histogram), profileSets: profileSets)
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
