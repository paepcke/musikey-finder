import AVFoundation
import Observation

@MainActor
@Observable
final class KeyFinderModel {
    enum Phase: Equatable { case idle, listening, finished, denied, failed }

    var phase: Phase = .idle
    var estimate: KeyEstimate?
    var secondsHeard: Double = 0
    var errorMessage: String?
    /// How the estimate wavered during the last session (shown after it ends).
    var summaryLines: [String] = []

    /// Listening stops by itself after this long.
    static let listenSeconds = 20.0

    private let pipeline = KeyPipeline()
    private var log: SessionLog?

    func toggle() async {
        if phase == .listening { stop() } else { await start() }
    }

    private var isStarting = false

    func start() async {
        guard !isStarting, phase != .listening else { return }
        isStarting = true
        defer { isStarting = false }
        guard await AVAudioApplication.requestRecordPermission() else {
            phase = .denied
            return
        }
        estimate = nil
        secondsHeard = 0
        errorMessage = nil
        summaryLines = []
        do {
            // Called on the analysis queue: hop to the main actor.
            try await pipeline.start { [weak self] estimate, seconds in
                Task { @MainActor [weak self] in self?.apply(estimate, seconds) }
            }
            log = SessionLog()
            phase = .listening
        } catch {
            errorMessage = error.localizedDescription
            phase = .failed
        }
    }

    /// Throw away the current session (if any) and listen again from zero.
    func restart() async {
        if phase == .listening {
            stop()
            // The session is deactivated asynchronously; give that a moment before activating it again.
            try? await Task.sleep(for: .milliseconds(300))
        }
        await start()
    }

    func stop() {
        guard phase == .listening else { return }
        pipeline.stop()
        summaryLines = log?.finish() ?? []
        log = nil
        phase = estimate == nil ? .idle : .finished
    }

    private func apply(_ newEstimate: KeyEstimate?, _ seconds: Double) {
        guard phase == .listening else { return }       // ignore stragglers after stop
        secondsHeard = seconds
        if let newEstimate {
            estimate = newEstimate
            log?.record(seconds: seconds, estimate: newEstimate)
        }
        if seconds >= Self.listenSeconds { stop() }
    }
}
