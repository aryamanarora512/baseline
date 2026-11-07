import SwiftUI

/// Today's background. While there's training left to do it's day: slate with a soft
/// glow at the horizon, warmer before a hard session. When the day's work is done, or
/// on a rest day, it's night, with stars. The change is the reward for finishing.
struct Sky: View {
    enum Mode: Equatable { case day, night }

    var mode: Mode
    var warm = false

    var body: some View {
        ZStack {
            AppBackground()
            LinearGradient(colors: [Color(hex: 0x2B3F4C), Color(hex: 0x2C363D)], startPoint: .top, endPoint: .center)
                .opacity(0.9)
                .ignoresSafeArea()
            RadialGradient(colors: [(warm ? Color.chartLine : Color.ice).opacity(warm ? 0.16 : 0.1), .clear],
                           center: UnitPoint(x: 0.5, y: 0.52), startRadius: 10, endRadius: 320)
                .ignoresSafeArea()
                .opacity(mode == .day ? 1 : 0)
            LinearGradient(colors: [Color(hex: 0x05080C), Color(hex: 0x0D141B), Color(hex: 0x141D25)], startPoint: .top, endPoint: .bottom)
                .ignoresSafeArea()
                .opacity(mode == .night ? 1 : 0)
            Stars()
                .ignoresSafeArea()
                .opacity(mode == .night ? 1 : 0)
        }
        .accessibilityHidden(true)
    }
}

/// A fixed field of stars that twinkle slowly. Still, with Reduce Motion.
private struct Stars: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private struct Star { let x, y, size, base, speed, phase: Double }

    private static let field: [Star] = {
        var state: UInt64 = 0x9E3779B97F4A7C15
        func next() -> Double {  // the same sky every time, with no stored state
            state &+= 0x9E3779B97F4A7C15
            var z = state
            z = (z ^ (z >> 30)) &* 0xBF58476D1CE4E5B9
            z = (z ^ (z >> 27)) &* 0x94D049BB133111EB
            return Double((z ^ (z >> 31)) >> 11) / Double(UInt64(1) << 53)
        }
        return (0..<110).map { _ in
            Star(x: next(), y: next() * 0.8, size: 0.5 + next() * next() * 1.5, base: 0.2 + next() * 0.65,
                 speed: 0.2 + next() * 0.7, phase: next() * .pi * 2)
        }
    }()

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 12, paused: reduceMotion)) { timeline in
            Canvas { context, size in
                let time = timeline.date.timeIntervalSinceReferenceDate
                for star in Self.field {
                    let twinkle = reduceMotion ? 0 : sin(time * star.speed + star.phase) * 0.22
                    context.opacity = max(0.05, min(1, star.base + twinkle))
                    let rect = CGRect(x: star.x * size.width, y: star.y * size.height, width: star.size, height: star.size)
                    context.fill(Path(ellipseIn: rect), with: .color(.white))
                }
            }
        }
    }
}

/// The moon's lit part. `phase` is 0 (new) to 1 (full), and it animates smoothly:
/// a right-hand half disc with a curved inner edge.
struct MoonLight: Shape {
    var phase: Double

    var animatableData: Double {
        get { phase }
        set { phase = newValue }
    }

    func path(in rect: CGRect) -> Path {
        let radius = min(rect.width, rect.height) / 2
        let center = CGPoint(x: rect.midX, y: rect.midY)
        let clamped = min(1, max(0, phase))
        guard clamped > 0.001 else { return Path() }
        var path = Path()
        path.addArc(center: center, radius: radius, startAngle: .degrees(-90), endAngle: .degrees(90), clockwise: false)
        // Back up the inner edge. It bulges right for a crescent and left past half.
        let bulge = radius * (1 - 2 * clamped)
        let steps = 48
        for step in 0...steps {
            let t = Double(step) / Double(steps)
            let angle = Double.pi * t
            path.addLine(to: CGPoint(x: center.x + bulge * sin(angle), y: center.y + radius * cos(angle)))
        }
        path.closeSubpath()
        return path
    }
}

/// The week as a moon: it fills as sessions get done, and it's full when the week is.
struct Moon: View {
    /// Done ÷ planned for the week.
    var phase: Double
    var size: CGFloat = 112

    var body: some View {
        ZStack {
            Circle().fill(Color.white.opacity(0.045)).frame(width: size * 1.36, height: size * 1.36)
            Circle().fill(RadialGradient(colors: [Color(hex: 0x2C3943), Color(hex: 0x161E25)], center: UnitPoint(x: 0.36, y: 0.32),
                                         startRadius: 0, endRadius: size * 0.75))
            Circle().stroke(Color.white.opacity(0.26), lineWidth: 1)
            MoonLight(phase: phase)
                .fill(RadialGradient(colors: [Color(hex: 0xFFFBF2), Color(hex: 0xDCE4EA)], center: UnitPoint(x: 0.62, y: 0.42),
                                     startRadius: 0, endRadius: size * 0.7))
                .shadow(color: Color.white.opacity(0.28), radius: size * 0.14)
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}
