import Foundation

/// Records how the key estimate evolves during one listening session.
///
/// - Prints one line per estimate to the Xcode console.
/// - Writes the same data to a tab-separated file in the app's Documents folder
///   (time, top-3 keys with correlations, and the 12-bin histogram) for offline analysis.
/// - Tracks how long each key stayed on top, so wavering can be summarized at the end.
///
/// Use from one actor/thread only (the model calls it from the main actor).
final class SessionLog {
    private(set) var fileURL: URL?
    private var handle: FileHandle?
    private var tenure: [String: Int] = [:]
    private var reports = 0
    private var lastBest: String?
    private var lastChangeSeconds = 0.0
    private(set) var switches = 0

    static let pitchClassLabels = ["C", "Cs", "D", "Ds", "E", "F", "Fs", "G", "Gs", "A", "As", "B"]

    static func documentsDirectory() -> URL? {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
    }

    /// Pass `directory: nil` to keep the log in memory and the console only (used by tests).
    init(directory: URL? = SessionLog.documentsDirectory()) {
        guard let directory else { return }
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyyMMdd-HHmmss"
        let url = directory.appendingPathComponent("musikey-\(formatter.string(from: Date())).tsv")
        let header = (["t_sec", "best", "r_best", "second", "r_second", "third", "r_third"]
                      + Self.pitchClassLabels.map { "h_" + $0 }).joined(separator: "\t") + "\n"
        if FileManager.default.createFile(atPath: url.path, contents: Data(header.utf8)),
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
        cols.append(contentsOf: hist.map { String(format: "%.4f", $0) })
        write(cols.joined(separator: "\t") + "\n")

        let t = String(format: "%5.1f", seconds)
        let parts = top.map { "\($0.name) \(String(format: "%.2f", $0.score))" }
        print("[musikey \(t)s] " + parts.joined(separator: "  |  "))

        let best = estimate.best.name
        tenure[best, default: 0] += 1
        reports += 1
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
