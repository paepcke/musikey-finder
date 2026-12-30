import SwiftUI
import UIKit

/// One screen: a big key name, the circle of fifths with a countdown in its middle, and a Listen/Stop button.
/// Tapping the middle of the circle starts a new listening round from zero, as on the watch.
/// The analysis (KeyFinderModel, KeyPipeline, ...) is the same code the watch app runs.
struct ContentView: View {
    @State private var model = KeyFinderModel()

    var body: some View {
        GeometryReader { geo in
            content(circleSide: Self.circleSide(for: geo.size))
        }
        // Dark, so the circle stands out the same way on every device, whatever the system appearance is.
        .preferredColorScheme(.dark)
    }

    /// 240 pt on a phone; on an iPad the circle grows with the screen, up to 560 pt.
    private static func circleSide(for size: CGSize) -> CGFloat {
        max(240, min(size.width * 0.7, size.height * 0.42, 560))
    }

    private func content(circleSide: CGFloat) -> some View {
        VStack(spacing: 24) {
            Spacer(minLength: 0)

            switch model.phase {
            case .denied:
                VStack(spacing: 12) {
                    Text("Microphone access is off.")
                        .font(.headline)
                    Text("Allow it in Settings, under Privacy & Security, Microphone.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                    Button("Open Settings") {
                        if let url = URL(string: UIApplication.openSettingsURLString) {
                            UIApplication.shared.open(url)
                        }
                    }
                }
            case .failed:
                Text(model.errorMessage ?? "Could not start the microphone.")
                    .font(.subheadline)
                    .multilineTextAlignment(.center)
            default:
                resultView(circleSide: circleSide)
            }

            Button {
                Task { await model.toggle() }
            } label: {
                Text(model.phase == .listening ? "Stop" : "Listen")
                    .font(.title2.weight(.semibold))
                    .frame(minWidth: 180, minHeight: 28)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)

            if model.phase == .finished {
                VStack(spacing: 4) {
                    ForEach(model.summaryLines, id: \.self) { line in
                        Text(line)
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
            }

            Spacer(minLength: 0)
        }
        .padding()
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onChange(of: model.phase) { _, phase in
            // Keep the screen on while listening, so the phone doesn't lock mid-session.
            UIApplication.shared.isIdleTimerDisabled = (phase == .listening)
        }
        .onDisappear { model.stop() }
        .task {
            // Test hook: launching with `-autolisten` starts listening without a tap.
            if ProcessInfo.processInfo.arguments.contains("-autolisten"), model.phase == .idle {
                await model.start()
            }
        }
    }

    @ViewBuilder
    private func resultView(circleSide: CGFloat) -> some View {
        if let estimate = model.estimate {
            Text(estimate.isConfident ? estimate.best.name : estimate.best.name + "?")
                .font(.system(size: 64 * min(circleSide / 240, 1.6), weight: .bold))
                .foregroundStyle(estimate.isConfident ? Color.primary : Color.orange)
                .minimumScaleFactor(0.5)
                .lineLimit(1)
            Text("or \(estimate.runnerUp.name)")
                .font(.title3)
                .foregroundStyle(.secondary)
            Text("\(estimate.isConfident ? "" : "unsure, ")votes \(estimate.agreement)/\(estimate.votes.count)")
                .font(.footnote)
                .foregroundStyle(estimate.isConfident ? Color.secondary : Color.orange)
            Text(String(format: "p %.2f, lead %.2f", estimate.best.score, estimate.margin))
                .font(.footnote)
                .foregroundStyle(.secondary)
        } else {
            Text(model.phase == .listening ? "Listening…" : "Play some music")
                .font(.system(size: 20 * min(circleSide / 240, 1.6)))
                .foregroundStyle(.secondary)
        }
        let side = circleSide
        ZStack {
            CircleOfFifthsView(best: model.estimate?.best,
                               runnerUp: model.estimate?.runnerUp,
                               isConfident: model.estimate?.isConfident ?? true)
            Button {
                Task { await model.restart() }
            } label: {
                centerLabel(side: side)
                    .frame(width: side * 0.4, height: side * 0.4)
                    .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(model.phase == .listening ? "Listen again from the start" : "Listen")
        }
        .frame(width: side, height: side)
    }

    /// The middle of the circle: a countdown ring while listening, the answer's tonic when finished, a microphone otherwise.
    @ViewBuilder
    private func centerLabel(side: CGFloat) -> some View {
        switch model.phase {
        case .listening:
            let heard = min(model.secondsHeard / KeyFinderModel.listenSeconds, 1)
            let remaining = max(0, Int((KeyFinderModel.listenSeconds - model.secondsHeard).rounded(.up)))
            ZStack {
                Circle().stroke(Color.secondary.opacity(0.3), lineWidth: 4)
                Circle().trim(from: 0, to: heard)
                    .stroke(Color.blue, style: StrokeStyle(lineWidth: 4, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                Text("\(remaining)")
                    .font(.system(size: side * 0.13, weight: .semibold).monospacedDigit())
            }
            .frame(width: side * 0.34, height: side * 0.34)
        case .finished:
            if let estimate = model.estimate {
                let parts = estimate.best.name.split(separator: " ")
                VStack(spacing: 0) {
                    Text(String(parts.first ?? ""))
                        .font(.system(size: side * 0.15, weight: .bold))
                    Text(String(parts.dropFirst().first ?? ""))
                        .font(.system(size: side * 0.07))
                        .foregroundStyle(.secondary)
                }
            } else {
                Image(systemName: "mic.fill").font(.system(size: side * 0.13))
            }
        default:
            Image(systemName: "mic.fill").font(.system(size: side * 0.13))
        }
    }
}

#Preview {
    ContentView()
}
