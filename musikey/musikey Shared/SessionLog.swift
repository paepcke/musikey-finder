import Foundation

/// Records how the key estimate evolves during one listening session.
///
/// - Prints one line per estimate to the Xcode console.
/// - Writes the same data to a tab-separated file in the app's Documents folder
///   (time, top-3 keys, how the profile sets voted, and the three 12-bin histograms: app h_, harmonic hh_, peak hp_) for offline analysis.
/// - Tracks how long each key stayed on top and how often the estimate was confident,
///   so wavering can be summarized at the end.
///
/// Use from one actor/thread only (the model calls it from the main actor).
final class SessionLog {
    private(set) var fileURL: URL?
    private var handle: FileHandle?
    private var tenure: [String: Int] = [:]
    private var reports = 0
    private var confidentReports = 0
    private var lastBest: String?
    private var lastChangeSeconds = 0.0
    private(set) var switches = 0

    static let pitchClassLabels = ["C", "Cs", "D", "Ds", "E", "F", "Fs", "G", "Gs", "A", "As", "B"]

    static func documentsDirectory() -> URL? {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
    }

    /// Pass `directory: nil` to keep the log in memory and the console only (used by tests).
    ///
    /// Columns: `r_best`, `r_second`, `r_third` are mean correlations over the profile sets;
    /// `agree` is how many sets chose the best key; `vote_<set>` is each set's own winner.
    init(directory: URL? = SessionLog.documentsDirectory()) {
        guard let directory else { return }
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyyMMdd-HHmmss"
        let url = directory.appendingPathComponent("musikey-\(formatter.string(from: Date())).tsv")
        let columns = ["t_sec", "best", "r_best", "second", "r_second", "third", "r_third", "agree", "confident"]
            + KeyDetector.profileSets.map { "vote_" + $0.name }
            + Self.pitchClassLabels.map { "h_" + $0 }
            + Self.pitchClassLabels.map { "hh_" + $0 }
            + Self.pitchClassLabels.map { "hp_" + $0 }
        if FileManager.default.createFile(atPath: url.path, contents: Data((columns.joined(separator: "\t") + "\n").utf8)),
           let handle = try? FileHandle(forWritingTo: url) {
            _ = try? handle.seekToEnd()
            self.handle = handle
            self.fileURL = url
        }
    }

    func record(seconds: Double, estimate: KeyEstimate) {
        let top = Array(estimate.ranked.prefix(3))
        let total = estimate.histogram.reduce(0, +)
        let hist = estimate.histogram.map { total > 0 ? $0 / total : 0 }

        var cols = [String(format: "%.1f", seconds)]
        for candidate in top {
            cols.append(candidate.name)
            cols.append(String(format: "%.3f", candidate.score))
        }
        cols.append("\(estimate.agreement)/\(estimate.votes.count)")
        cols.append(estimate.isConfident ? "yes" : "no")
        cols.append(contentsOf: estimate.votes.map { $0.best.name })
        cols.append(contentsOf: hist.map { String(format: "%.4f", $0) })
        for extra in [estimate.features.harmonic, estimate.features.peak] {
            let sum = extra.reduce(0, +)
            cols.append(contentsOf: extra.map { String(format: "%.4f", sum > 0 ? $0 / sum : 0) })
        }
        write(cols.joined(separator: "\t") + "\n")

        let t = String(format: "%5.1f", seconds)
        let parts = top.map { "\($0.name) \(String(format: "%.2f", $0.score))" }
        let flag = estimate.isConfident ? "" : "  UNSURE"
        print("[musikey \(t)s] " + parts.joined(separator: "  |  ")
              + "  (votes \(estimate.agreement)/\(estimate.votes.count)\(flag))")

        let best = estimate.best.name
        tenure[best, default: 0] += 1
        reports += 1
        if estimate.isConfident { confidentReports += 1 }
        if let lastBest, lastBest != best {
            switches += 1
            lastChangeSeconds = seconds
        }
        lastBest = best
    }

    /// Closes the file and returns short summary lines for the watch screen.
    func finish() -> [String] {
        var lines: [String] = []
        let ranked = tenure.sorted { $0.value != $1.value ? $0.value > $1.value : $0.key < $1.key }
        for (name, count) in ranked.prefix(3) {
            let percent = reports == 0 ? 0 : Int((Double(count) / Double(reports) * 100).rounded())
            lines.append("\(name) \(percent)%")
        }
        if switches > 0 {
            lines.append("\(switches) switch\(switches == 1 ? "" : "es"), settled at \(String(format: "%.0f", lastChangeSeconds)) s")
        }
        if reports > 0, confidentReports < reports {
            let unsure = Int((Double(reports - confidentReports) / Double(reports) * 100).rounded())
            lines.append("unsure \(unsure)% of the time")
        }

        print("[musikey] summary: " + lines.joined(separator: " · "))
        if let fileURL { print("[musikey] log file: \(fileURL.path)") }
        write("# summary\t" + lines.joined(separator: " | ") + "\n")
        try? handle?.close()
        handle = nil
        return lines
    }

    private func write(_ text: String) {
        try? handle?.write(contentsOf: Data(text.utf8))
    }
}
