import SwiftUI
import UIKit

/// One screen: a big key name, a progress bar while listening, and a Listen/Stop button.
/// The analysis (KeyFinderModel, KeyPipeline, ...) is the same code the watch app runs.
struct ContentView: View {
    @State private var model = KeyFinderModel()

    var body: some View {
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
                resultView
            }

            if model.phase == .listening {
                ProgressView(value: min(model.secondsHeard / KeyFinderModel.listenSeconds, 1))
                    .frame(maxWidth: 320)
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
        .frame(maxWidth: 520, maxHeight: .infinity)
        .frame(maxWidth: .infinity)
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
    private var resultView: some View {
        if let estimate = model.estimate {
            Text(estimate.isConfident ? estimate.best.name : estimate.best.name + "?")
                .font(.system(size: 64, weight: .bold))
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
                .font(.title3)
                .foregroundStyle(.secondary)
        }
        CircleOfFifthsView(best: model.estimate?.best,
                           runnerUp: model.estimate?.runnerUp,
                           isConfident: model.estimate?.isConfident ?? true)
            .frame(width: 240, height: 240)
    }
}

#Preview {
    ContentView()
}
