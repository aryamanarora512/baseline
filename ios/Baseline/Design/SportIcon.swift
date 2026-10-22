import SwiftUI

/// Monochrome line illustrations drawn on a 48-point grid, then scaled.
/// They take the surrounding foreground colour, so they always match the ink.
struct SportGlyph: Shape {
    let sport: SportView

    func path(in rect: CGRect) -> Path {
        var path = Path()
        switch sport {
        case .cycling: Self.bicycle(&path)
        case .running: Self.runner(&path)
        case .strength: Self.barbell(&path)
        case .swimming: Self.swimmer(&path)
        case .triathlon:
            // Swim, bike, and run at half scale, arranged as a triangle.
            for (draw, dx, dy) in [(Self.swimmer, 12.0, 0.0), (Self.bicycle, 0.0, 22.0), (Self.runner, 24.0, 22.0)] {
                var part = Path()
                draw(&part)
                path.addPath(part, transform: CGAffineTransform(translationX: dx, y: dy).scaledBy(x: 0.5, y: 0.5))
            }
        }
        let scale = min(rect.width, rect.height) / 48
        return path.applying(CGAffineTransform(translationX: rect.minX, y: rect.minY).scaledBy(x: scale, y: scale))
    }

    private static func lines(_ path: inout Path, _ points: [(CGFloat, CGFloat)]) {
        path.move(to: CGPoint(x: points[0].0, y: points[0].1))
        for point in points.dropFirst() { path.addLine(to: CGPoint(x: point.0, y: point.1)) }
    }

    private static func circle(_ path: inout Path, _ x: CGFloat, _ y: CGFloat, _ r: CGFloat) {
        path.addEllipse(in: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r))
    }

    private static func bicycle(_ path: inout Path) {
        circle(&path, 11, 31, 8)
        circle(&path, 37, 31, 8)
        lines(&path, [(11, 31), (22, 31), (32, 19), (18, 19), (11, 31)])  // frame
        lines(&path, [(22, 31), (17, 16)])  // seat tube
        lines(&path, [(14, 16), (20, 16)])  // saddle
        lines(&path, [(37, 31), (30, 14), (35, 14)])  // fork and bars
    }

    private static func runner(_ path: inout Path) {
        circle(&path, 30, 8, 3.5)
        lines(&path, [(28, 14), (23, 26)])
        lines(&path, [(27, 16), (33, 21), (38, 18)])
        lines(&path, [(27, 16), (21, 20), (17, 24)])
        lines(&path, [(23, 26), (31, 30), (28, 39), (32, 40)])
        lines(&path, [(23, 26), (18, 34), (10, 32)])
    }

    private static func barbell(_ path: inout Path) {
        lines(&path, [(4, 24), (9, 24)])
        lines(&path, [(17, 24), (31, 24)])
        lines(&path, [(39, 24), (44, 24)])
        for (x, y, h) in [(9.0, 12.0, 24.0), (13.0, 16.0, 16.0), (35.0, 12.0, 24.0), (31.0, 16.0, 16.0)] {
            path.addRoundedRect(in: CGRect(x: x, y: y, width: 4, height: h), cornerSize: CGSize(width: 1, height: 1))
        }
    }

    private static func swimmer(_ path: inout Path) {
        circle(&path, 14, 22, 3.5)
        path.move(to: CGPoint(x: 19, y: 25))
        path.addCurve(to: CGPoint(x: 40, y: 19), control1: CGPoint(x: 24, y: 15), control2: CGPoint(x: 32, y: 13))
        for y in [32.0, 39.0] {
            path.move(to: CGPoint(x: 4, y: y))
            for i in 0..<4 {
                let x0 = 4 + 10 * CGFloat(i)
                let dy: CGFloat = i.isMultiple(of: 2) ? -3.5 : 3.5
                path.addCurve(to: CGPoint(x: x0 + 10, y: y),
                              control1: CGPoint(x: x0 + 4, y: y + dy),
                              control2: CGPoint(x: x0 + 6, y: y + dy))
            }
        }
    }
}

struct SportIcon: View {
    let sport: SportView
    var size: CGFloat = 48

    var body: some View {
        SportGlyph(sport: sport)
            .stroke(style: StrokeStyle(lineWidth: size / 48 * (sport == .triathlon ? 1.8 : 2), lineCap: .round, lineJoin: .round))
            .frame(width: size, height: size)
            .accessibilityHidden(true)  // always shown next to a text label
    }
}

#Preview {
    HStack(spacing: 16) {
        ForEach([SportView.cycling, .running, .strength, .swimming, .triathlon]) { SportIcon(sport: $0, size: 56) }
    }
    .padding()
    .foregroundStyle(.ink)
    .background(AppBackground())
}
