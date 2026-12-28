import SwiftUI
import WatchKit

struct ContentView: View {
    private enum Page { case result, circle }

    @State private var model = KeyFinderModel()
    @State private var page = Page.result

    var body: some View {
        // Two vertical pages (Digital Crown or swipe): the result, then the circle of fifths with the answer marked.
        TabView(selection: $page) {
            resultPage.tag(Page.result)
            circlePage.tag(Page.circle)
        }
        .tabViewStyle(.verticalPage)
        .onChange(of: model.phase) { old, new in
            if new == .listening { page = .circle }          // show the live circle while listening
            // A tap on the wrist when the full 20 s have been heard (not after a manual stop).
            if old == .listening, new == .finished, model.secondsHeard >= KeyFinderModel.listenSeconds {
                WKInterfaceDevice.current().play(.success)
            }
        }
        .onDisappear { model.stop() }
        .task {
            // Test hook: `xcrun simctl launch <udid> <bundle id> -autolisten` starts listening without a tap.
            if ProcessInfo.processInfo.arguments.contains("-autolisten"), model.phase == .idle {
                await model.start()
            }
        }
    }

    /// The circle with a round button in its middle: mic when idle, a countdown ring while listening, the answer when
    /// finished. Tapping it listens (again) from zero, also in the middle of a session.
    private var circlePage: some View {
        VStack(spacing: 4) {
            GeometryReader { geo in
                let side = min(geo.size.width, geo.size.height)
                ZStack {
                    CircleOfFifthsView(best: model.estimate?.best,
                                       runnerUp: model.estimate?.runnerUp,
                                       isConfident: model.estimate?.isConfident ?? true)
                        .frame(width: side, height: side)
                    Button {
                        Task { await model.restart() }
                    } label: {
                        centerLabel(side: side)
                            .frame(width: side * 0.5, height: side * 0.5)
                            .contentShape(Circle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(model.phase == .listening ? "Listen again from the start" : "Listen")
                }
                .frame(width: geo.size.width, height: geo.size.height)
            }
            .aspectRatio(1, contentMode: .fit)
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

    @ViewBuilder
    private func centerLabel(side: CGFloat) -> some View {
        switch model.phase {
        case .listening:
            let heard = min(model.secondsHeard / KeyFinderModel.listenSeconds, 1)
            let remaining = max(0, Int((KeyFinderModel.listenSeconds - model.secondsHeard).rounded(.up)))
            ZStack {
                Circle().stroke(Color.secondary.opacity(0.3), lineWidth: 3)
                Circle().trim(from: 0, to: heard)
                    .stroke(Color.blue, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                Text("\(remaining)")
                    .font(.system(size: side * 0.13, weight: .semibold).monospacedDigit())
            }
            .frame(width: side * 0.36, height: side * 0.36)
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
