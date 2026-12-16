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

    /// Listening stops by itself after this long.
    static let listenSeconds = 20.0

    private let pipeline = KeyPipeline()

    func toggle() async {
        if phase == .listening { stop() } else { await start() }
    }

    func start() async {
        guard await AVAudioApplication.requestRecordPermission() else {
            phase = .denied
            return
        }
        estimate = nil
        secondsHeard = 0
        errorMessage = nil
        do {
            try pipeline.start { [weak self] estimate, seconds in
                // Called on the analysis queue: hop to the main actor.
                Task { @MainActor in self?.apply(estimate, seconds) }
            }
            phase = .listening
        } catch {
            errorMessage = error.localizedDescription
            phase = .failed
        }
    }

    func stop() {
        guard phase == .listening else { return }
        pipeline.stop()
        phase = estimate == nil ? .idle : .finished
    }

    private func apply(_ newEstimate: KeyEstimate?, _ seconds: Double) {
        guard phase == .listening else { return }       // ignore stragglers after stop
        secondsHeard = seconds
        if let newEstimate { estimate = newEstimate }
        if seconds >= Self.listenSeconds { stop() }
    }
}
