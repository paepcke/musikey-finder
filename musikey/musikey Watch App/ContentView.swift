import SwiftUI

struct ContentView: View {
    @State private var model = KeyFinderModel()

    var body: some View {
        ScrollView {
            VStack(spacing: 6) {
                switch model.phase {
                case .denied:
                    Text("Microphone access is off. Enable it in the Watch app on your iPhone.")
                        .font(.footnote)
                case .failed:
                    Text(model.errorMessage ?? "Could not start the microphone.")
                        .font(.footnote)
                default:
                    resultView
                }

                if model.phase == .listening {
                    ProgressView(value: min(model.secondsHeard / KeyFinderModel.listenSeconds, 1))
                }

                Button(model.phase == .listening ? "Stop" : "Listen") {
                    Task { await model.toggle() }
                }

                if model.phase == .finished {
                    ForEach(model.summaryLines, id: \.self) { line in
                        Text(line)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                }
            }
            .padding(.horizontal)
        }
        .onDisappear { model.stop() }
    }

    @ViewBuilder
    private var resultView: some View {
        if let estimate = model.estimate {
            Text(estimate.best.name)
                .font(.title2.bold())
                .minimumScaleFactor(0.6)
                .lineLimit(1)
            Text("or \(estimate.runnerUp.name)")
                .font(.footnote)
                .foregroundStyle(.secondary)
            Text(String(format: "r %.2f, lead %.2f", estimate.best.score, estimate.margin))
                .font(.caption2)
                .foregroundStyle(.secondary)
        } else {
            Text(model.phase == .listening ? "Listening…" : "Play some music")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }
}

#Preview {
    ContentView()
}
