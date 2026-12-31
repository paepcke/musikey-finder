#if DEBUG
import AVFoundation

/// Debug-only "screenshot mode": lets the app analyze an audio file instead of the microphone,
/// for App Store screenshots taken in a simulator (which may have no usable microphone).
/// Compiled out of Release builds. How to use it: docs/screenshot_mode/README.md
nonisolated enum ScreenshotAudio {
    private static func value(after flag: String) -> String? {
        let args = ProcessInfo.processInfo.arguments
        guard let i = args.firstIndex(of: flag), i + 1 < args.count else { return nil }
        return args[i + 1]
    }

    /// The file given after `-demo-audio` on the launch arguments; nil in normal use.
    static var fileURL: URL? {
        value(after: "-demo-audio").map { URL(fileURLWithPath: $0) }
    }

    /// Seconds to skip at the start of the file (`-demo-start`, default 0).
    static var startSeconds: Double {
        value(after: "-demo-start").flatMap(Double.init) ?? 0
    }

    /// The file's first channel from `startSeconds` on, and its sample rate.
    static func loadMono(_ url: URL, from startSeconds: Double) throws -> (samples: [Float], sampleRate: Double) {
        let file = try AVAudioFile(forReading: url)
        let format = file.processingFormat                       // Float32, one array per channel
        let start = AVAudioFramePosition(startSeconds * format.sampleRate)
        guard start >= 0, start < file.length else {
            throw NSError(domain: "musikey", code: 2,
                          userInfo: [NSLocalizedDescriptionKey: "-demo-start is past the end of the audio file."])
        }
        file.framePosition = start
        guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(file.length - start)),
              (try? file.read(into: buffer)) != nil,
              let channels = buffer.floatChannelData else {
            throw NSError(domain: "musikey", code: 3,
                          userInfo: [NSLocalizedDescriptionKey: "Could not read the demo audio file."])
        }
        let samples = Array(UnsafeBufferPointer(start: channels[0], count: Int(buffer.frameLength)))
        return (samples, format.sampleRate)
    }
}
#endif
