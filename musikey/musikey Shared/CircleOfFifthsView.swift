import SwiftUI

/// The circle of fifths, drawn so that it can show where the app's answer sits.
/// Outer ring: the 12 major keys, a fifth apart going clockwise from C at the top.
/// Inner ring: the 12 minor keys, each placed next to the major key that shares its notes.
    /// Minor keys are labeled in lowercase (a, e, c♯ ...), as on the usual circle of fifths, so an inner "e" is never mistaken for an outer "E".
/// Filled: the answer (orange when the app is unsure). The runner-up gets the same color, at the intensity of its probability
/// divided by the answer's (at least 0.10), so a runner-up far behind is barely visible. Nothing else is colored:
/// every highlighted cell is something the app reported.
struct CircleOfFifthsView: View {
    var best: KeyCandidate?
    var runnerUp: KeyCandidate?
    var isConfident = true

    /// Ring (0 outer = major, 1 inner = minor) and position on the circle (0 = top, clockwise) of a key.
    nonisolated static func slot(_ key: KeyCandidate) -> (ring: Int, index: Int) {
        let majorTonic = key.mode == .major ? key.tonic : (key.tonic + 3) % 12   // relative major of a minor key
        return (key.mode == .major ? 0 : 1, (majorTonic * 7) % 12)
    }

    nonisolated private static func label(ring: Int, index: Int) -> String {
        let majorTonic = (index * 7) % 12
        return ring == 0 ? KeyDetector.majorNames[majorTonic] : KeyDetector.minorNames[(majorTonic + 9) % 12].lowercased()
    }

    /// One ring segment as a polygon (avoids the flipped-axis confusion of arc directions).
    nonisolated private static func segment(center: CGPoint, inner: CGFloat, outer: CGFloat, index: Int) -> Path {
        let mid = -90.0 + Double(index) * 30.0
        let start = mid - 14.3, end = mid + 14.3
        let n = 8
        func point(_ radius: CGFloat, _ degrees: Double) -> CGPoint {
            let t = degrees * .pi / 180
            return CGPoint(x: center.x + radius * CGFloat(cos(t)), y: center.y + radius * CGFloat(sin(t)))
        }
        var path = Path()
        path.move(to: point(outer, start))
        for i in 1...n { path.addLine(to: point(outer, start + (end - start) * Double(i) / Double(n))) }
        for i in 0...n { path.addLine(to: point(inner, end - (end - start) * Double(i) / Double(n))) }
        path.closeSubpath()
        return path
    }

    var body: some View {
        // Copies for the drawing closure, which may run off the main actor.
        let best = best, runnerUp = runnerUp, isConfident = isConfident
        return Canvas { context, size in
            let radius = min(size.width, size.height) / 2
            let center = CGPoint(x: size.width / 2, y: size.height / 2)
            let accent: Color = isConfident ? .blue : .orange
            let bestSlot = best.map(Self.slot)
            let runnerSlot = runnerUp.map(Self.slot)

            for ring in 0..<2 {
                let outer = ring == 0 ? radius : radius * 0.64
                let inner = ring == 0 ? radius * 0.66 : radius * 0.40
                let labelRadius = (outer + inner) / 2
                for index in 0..<12 {
                    let path = Self.segment(center: center, inner: inner, outer: outer, index: index)
                    var fill = Color.secondary.opacity(0.18)
                    var textColor = Color.primary
                    var isBest = false
                    if let b = bestSlot, b.ring == ring, b.index == index {
                        fill = accent; textColor = .white; isBest = true
                    } else if let r = runnerSlot, r.ring == ring, r.index == index {
                        // How strong the runner-up is next to the answer: its probability over the answer's.
                        let ratio = (runnerUp?.score ?? 0) / max(best?.score ?? 1, 0.0001)
                        fill = accent.opacity(min(1, max(0.10, ratio)))
                    }
                    context.fill(path, with: .color(fill))
                    let angle = (-90.0 + Double(index) * 30.0) * .pi / 180
                    let at = CGPoint(x: center.x + labelRadius * CGFloat(cos(angle)),
                                     y: center.y + labelRadius * CGFloat(sin(angle)))
                    let fontSize = radius * (ring == 0 ? 0.15 : 0.12)
                    context.draw(Text(Self.label(ring: ring, index: index))
                                    .font(.system(size: fontSize, weight: isBest ? .bold : .regular))
                                    .foregroundStyle(textColor),
                                 at: at)
                }
            }
        }
        .aspectRatio(1, contentMode: .fit)
        .accessibilityElement()
        .accessibilityLabel(best.map { "Circle of fifths. Answer \($0.name)." } ?? "Circle of fifths")
    }
}

#Preview {
    CircleOfFifthsView(best: KeyCandidate(tonic: 7, mode: .major, score: 0.84),
                       runnerUp: KeyCandidate(tonic: 0, mode: .major, score: 0.06))
        .padding()
}
