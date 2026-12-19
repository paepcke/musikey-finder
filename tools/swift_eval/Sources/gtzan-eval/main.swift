import Foundation

// Runs the watch app's real ChromaAnalyzer and KeyDetector over the GTZAN clips (no speaker, no microphone).
// ChromaAnalyzer.swift, KeyDetector.swift and LearnedModel.swift in this folder are symlinks to the watch app's own files.
//
// From the project root:
//   swift run -c release --package-path tools/swift_eval gtzan-eval -- --out tools/data/gtzan_swift.csv
// Options: --root test_music/gtzan  --genre country  --offset 0  --seconds 20  --limit 50  --stride 10 (every 10th row)  --out FILE
// Then compare with the Python port:
//   tools/eval_gtzan.py --out tools/data/gtzan_eval.csv
//   tools/compare_eval.py tools/data/gtzan_eval.csv tools/data/gtzan_swift.csv

struct EvalError: Error, CustomStringConvertible {
    let description: String
}

func loadWav(_ url: URL) throws -> (samples: [Float], sampleRate: Double) {
    let d = try Data(contentsOf: url)
    func u16(_ o: Int) -> Int { Int(d[o]) | (Int(d[o + 1]) << 8) }
    func u32(_ o: Int) -> Int { u16(o) | (u16(o + 2) << 16) }
    guard d.count > 44, String(decoding: d[0..<4], as: UTF8.self) == "RIFF" else {
        throw EvalError(description: "\(url.path): not a RIFF/WAV file")
    }
    var pos = 12
    var channels = 1, rate = 22_050, bits = 16
    var dataStart = 0, dataEnd = 0
    while pos + 8 <= d.count {
        let id = String(decoding: d[pos..<(pos + 4)], as: UTF8.self)
        let size = u32(pos + 4)
        let body = pos + 8
        if id == "fmt " {
            channels = u16(body + 2)
            rate = u32(body + 4)
            bits = u16(body + 14)
        } else if id == "data" {
            dataStart = body
            dataEnd = min(body + size, d.count)
            break
        }
        pos = body + size + (size & 1)
    }
    guard bits == 16, dataEnd > dataStart else {
        throw EvalError(description: "\(url.path): need 16-bit PCM with a data chunk")
    }
    let frames = (dataEnd - dataStart) / (2 * channels)
    var out = [Float](repeating: 0, count: frames)
    for i in 0..<frames {
        var sum: Float = 0
        for c in 0..<channels {
            let o = dataStart + (i * channels + c) * 2
            sum += Float(Int16(bitPattern: UInt16(d[o]) | (UInt16(d[o + 1]) << 8))) / 32768
        }
        out[i] = sum / Float(channels)
    }
    return (out, Double(rate))
}

// MARK: - command line

var root = "test_music/gtzan"
var genreFilter: String?
var offset = 0.0
var seconds = 20.0
var limit = 0
var stride = 1
var outPath: String?

var args = Array(CommandLine.arguments.dropFirst())
while !args.isEmpty {
    let flag = args.removeFirst()
    func value() -> String {
        guard !args.isEmpty else { fatalError("missing value after \(flag)") }
        return args.removeFirst()
    }
    switch flag {
    case "--root": root = value()
    case "--genre": genreFilter = value()
    case "--offset": offset = Double(value()) ?? 0
    case "--seconds": seconds = Double(value()) ?? 20
    case "--limit": limit = Int(value()) ?? 0
    case "--stride": stride = max(1, Int(value()) ?? 1)
    case "--out": outPath = value()
    case "--": continue
    default: fatalError("unknown option \(flag)")
    }
}

// MARK: - run

let rootURL = URL(fileURLWithPath: root)
let manifestText = try String(contentsOf: rootURL.appendingPathComponent("manifest.csv"), encoding: .utf8)
var manifestLines = manifestText.split(whereSeparator: \.isNewline).map(String.init)
let header = manifestLines.removeFirst().split(separator: ",", omittingEmptySubsequences: false).map(String.init)
guard let iWav = header.firstIndex(of: "wav"), let iGenre = header.firstIndex(of: "genre") else {
    fatalError("manifest.csv needs wav and genre columns")
}
var rows = manifestLines.map { $0.split(separator: ",", omittingEmptySubsequences: false).map(String.init) }
if let genreFilter { rows = rows.filter { $0[iGenre] == genreFilter } }
if stride > 1 { rows = rows.enumerated().filter { $0.offset % stride == 0 }.map { $0.element } }
if limit > 0 { rows = Array(rows.prefix(limit)) }

var output = ["wav,genre,found,r,votes,confident,frames"]
var skipped = 0
for (n, row) in rows.enumerated() {
    let (all, sampleRate) = try loadWav(rootURL.appendingPathComponent(row[iWav]))
    let start = min(Int(offset * sampleRate), all.count)
    let end = min(start + Int(seconds * sampleRate), all.count)
    let analyzer = ChromaAnalyzer(sampleRate: sampleRate)
    var i = start
    while i < end {                                   // feed in 4096-sample chunks, like the live tap
        let j = min(i + 4096, end)
        analyzer.process(Array(all[i..<j]))
        i = j
    }
    guard analyzer.frameCount >= 3, let est = KeyDetector.estimate(features: analyzer.features) else {
        skipped += 1
        continue
    }
    let r = String(format: "%.3f", est.best.score)
    output.append("\(row[iWav]),\(row[iGenre]),\(est.best.name),\(r),\(est.agreement),\(est.isConfident ? 1 : 0),\(analyzer.frameCount)")
    if (n + 1) % 100 == 0 { FileHandle.standardError.write(Data("\(n + 1)/\(rows.count)\n".utf8)) }
}

let text = output.joined(separator: "\n") + "\n"
if let outPath {
    try Data(text.utf8).write(to: URL(fileURLWithPath: outPath))          // in place, not write-then-rename
    let size = (try? FileManager.default.attributesOfItem(atPath: outPath)[.size] as? Int) ?? -1
    print("\(output.count - 1) tracks analyzed, \(skipped) skipped -> \(outPath) (\(size) bytes on disk)")
} else {
    print(text, terminator: "")
}
