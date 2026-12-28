import SwiftUI

struct ContentView: View {
    @State private var model = KeyFinderModel()

    var body: some View {
        // Two vertical pages (Digital Crown or swipe): the result, then the circle of fifths with the answer marked.
        TabView {
            resultPage
            circlePage
        }
        .tabViewStyle(.verticalPage)
        .onDisappear { model.stop() }
        .task {
            // Test hook: `xcrun simctl launch <udid> <bundle id> -autolisten` starts listening without a tap.
            if ProcessInfo.processInfo.arguments.contains("-autolisten"), model.phase == .idle {
                await model.start()
            }
        }
    }

    private var circlePage: some View {
        VStack(spacing: 4) {
            CircleOfFifthsView(best: model.estimate?.best,
                               runnerUp: model.estimate?.runnerUp,
                               isConfident: model.estimate?.isConfident ?? true)
            if let estimate = model.estimate {
                Text("\(estimate.best.name), or \(estimate.runnerUp.name)")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
            }
        }
        .padding(.horizontal, 4)
    }

    private var resultPage: some View {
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
    }

    @ViewBuilder
    private var resultView: some View {
        if let estimate = model.estimate {
            Text(estimate.isConfident ? estimate.best.name : estimate.best.name + "?")
                .font(.title2.bold())
                .foregroundStyle(estimate.isConfident ? Color.primary : Color.orange)
                .minimumScaleFactor(0.6)
                .lineLimit(1)
            Text("or \(estimate.runnerUp.name)")
                .font(.footnote)
                .foregroundStyle(.secondary)
            Text("\(estimate.isConfident ? "" : "unsure, ")votes \(estimate.agreement)/\(estimate.votes.count)")
                .font(.caption2)
                .foregroundStyle(estimate.isConfident ? Color.secondary : Color.orange)
            Text(String(format: "p %.2f, lead %.2f", estimate.best.score, estimate.margin))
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
