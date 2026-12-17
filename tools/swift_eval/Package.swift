// swift-tools-version:5.9
import PackageDescription

// Runs the watch app's real ChromaAnalyzer and KeyDetector (symlinked, not copied) over WAV files on the Mac.
let package = Package(
    name: "gtzan-eval",
    platforms: [.macOS(.v13)],
    targets: [
        .executableTarget(name: "gtzan-eval", path: "Sources/gtzan-eval")
    ]
)
