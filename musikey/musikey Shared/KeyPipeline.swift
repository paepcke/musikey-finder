import AVFoundation
import Foundation

/// Owns the microphone tap and the analyzer. All analysis runs on one serial queue;
/// results are reported on that queue, so callers must hop to the main actor themselves.
///
/// `nonisolated` matters here: the audio tap runs on a real-time audio thread, and a
/// main-actor-isolated closure would trap at runtime if called from there.
nonisolated final class KeyPipeline: @unchecked Sendable {
    // Replaced in start(), once the audio session is active: an engine built earlier can keep a stale input format
    // (seen as error -10868 in the iPad simulator).
    private var engine = AVAudioEngine()
    private let queue = DispatchQueue(label: "musikey.analysis")
#if DEBUG
    private var demoTask: Task<Void, Never>?       // screenshot mode only: see ScreenshotMode/ScreenshotAudio.swift
#endif

    // Touched only on `queue`.
    private var analyzer: ChromaAnalyzer?
    private var onUpdate: (@Sendable (KeyEstimate?, Double) -> Void)?
    private var samplesSeen = 0
    private var samplesAtLastReport = 0

    /// Call after microphone permission has been granted.
    /// `@concurrent`: runs off the main actor, so the audio-session calls cannot hang the UI.
    @concurrent
    func start(onUpdate: @escaping @Sendable (KeyEstimate?, Double) -> Void) async throws {
#if DEBUG
        if let url = ScreenshotAudio.fileURL {
            try startFromFile(url, onUpdate: onUpdate)
            return
        }
#endif
        let session = AVAudioSession.sharedInstance()
        // .measurement turns off the system's automatic gain / voice processing,
        // which would otherwise distort the spectrum we want to measure.
        try session.setCategory(.record, mode: .measurement)
        if #available(iOS 27.0, watchOS 27.0, *) {
            guard try await session.activate() else {
                throw NSError(domain: "musikey", code: 1,
                              userInfo: [NSLocalizedDescriptionKey: "Could not start the microphone."])
            }
        } else {
            try session.setActive(true)
        }

        engine = AVAudioEngine()
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        let sampleRate = format.sampleRate

        queue.sync {
            self.analyzer = ChromaAnalyzer(sampleRate: sampleRate)
            self.onUpdate = onUpdate
            self.samplesSeen = 0
            self.samplesAtLastReport = 0
        }

        if #available(iOS 27.0, watchOS 27.0, *) {
            // The new tap hands over read-only, Sendable buffers (and wants 100 to 400 ms of audio per call).
            let frames = AVAudioFrameCount(sampleRate * 0.2)
            try input.installAudioTap(onBus: 0, bufferSize: frames, format: format) { [weak self] buffer, _ in
                guard let self, case .float(let channel) = buffer.channelData(0) else { return }
                // Copy out right away; channel 0 is enough for key analysis.
                var samples = [Float]()
                samples.reserveCapacity(buffer.frameLength)
                for i in 0..<buffer.frameLength { samples.append(channel[i]) }
                self.queue.async { self.handle(samples) }
            }
        } else {
            input.installTap(onBus: 0, bufferSize: 4096, format: format) { [weak self] buffer, _ in
                guard let self, let channels = buffer.floatChannelData else { return }
                let samples = Array(UnsafeBufferPointer(start: channels[0], count: Int(buffer.frameLength)))
                self.queue.async { self.handle(samples) }
            }
        }
        engine.prepare()
        try engine.start()
    }

#if DEBUG
    /// Screenshot mode: feed an audio file to the analyzer, paced in real time, instead of using the microphone.
    private func startFromFile(_ url: URL, onUpdate: @escaping @Sendable (KeyEstimate?, Double) -> Void) throws {
        let (samples, rate) = try ScreenshotAudio.loadMono(url, from: ScreenshotAudio.startSeconds)
        queue.sync {
            self.analyzer = ChromaAnalyzer(sampleRate: rate)
            self.onUpdate = onUpdate
            self.samplesSeen = 0
            self.samplesAtLastReport = 0
        }
        let chunk = Int(rate * 0.2)
        demoTask = Task.detached { [weak self] in
            var index = 0
            while index < samples.count, !Task.isCancelled {
                let piece = Array(samples[index..<min(index + chunk, samples.count)])
                index += chunk
                self?.queue.async { self?.handle(piece) }
                try? await Task.sleep(for: .milliseconds(200))
            }
        }
    }
#endif

    func stop() {
#if DEBUG
        if let task = demoTask {
            task.cancel()
            demoTask = nil
            queue.sync { self.onUpdate = nil }
            return
        }
#endif
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        if #available(iOS 27.0, watchOS 27.0, *) {
            AVAudioSession.sharedInstance().deactivate { _, _ in }      // asynchronous: does not block the caller
        } else {
            try? AVAudioSession.sharedInstance().setActive(false)
        }
        queue.sync { self.onUpdate = nil }
    }

    private func handle(_ samples: [Float]) {
        guard let analyzer, let onUpdate else { return }
        analyzer.process(samples)
        samplesSeen += samples.count

        let reportEvery = Int(analyzer.sampleRate * 0.5)            // twice a second
        guard samplesSeen - samplesAtLastReport >= reportEvery else { return }
        samplesAtLastReport = samplesSeen

        let estimate = analyzer.frameCount >= 3
            ? KeyDetector.estimate(features: analyzer.features)
            : nil
        onUpdate(estimate, Double(samplesSeen) / analyzer.sampleRate)
    }
}
