import SwiftUI

/// The coach, drawn as a turning wireframe globe with a light at its centre.
/// It's real geometry: points on a sphere, rotated and projected each frame, with the
/// far side fainter. It idles slowly, ripples with your voice, and spins up while thinking.
struct CoachSphere: View {
    enum Mood: Equatable { case idle, listening, thinking, unavailable }

    var mood: Mood = .idle
    /// Microphone level, 0 to 1, while listening.
    var level: Double = 0
    var size: CGFloat = 300
    /// Fewer lines and frames for the small button in the tab bar.
    var compact = false

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var lineColor: Color { Color(hex: mood == .unavailable ? 0x7D8A95 : 0x69AEDD) }

    var body: some View {
        TimelineView(.animation(minimumInterval: compact ? 1.0 / 20 : 1.0 / 60, paused: reduceMotion)) { timeline in
            Canvas { context, canvasSize in
                draw(in: &context, size: canvasSize, time: reduceMotion ? 0 : timeline.date.timeIntervalSinceReferenceDate)
            }
        }
        .frame(width: size, height: size)
        .background {
            if !compact {
                RadialGradient(colors: [lineColor.opacity(0.32), lineColor.opacity(0.08), .clear], center: .center,
                               startRadius: 0, endRadius: size * 0.62)
                    .frame(width: size * 1.5, height: size * 1.5)
            }
        }
        .accessibilityHidden(true)
    }

    private func draw(in context: inout GraphicsContext, size canvas: CGSize, time: TimeInterval) {
        let radius = min(canvas.width, canvas.height) / 2 * 0.94
        let center = CGPoint(x: canvas.width / 2, y: canvas.height / 2)
        let speed: Double = switch mood {
        case .thinking: 1.5
        case .listening: 0.5
        case .idle: 0.16
        case .unavailable: 0.05
        }
        let spin = time * speed
        let tilt = -0.12 + sin(time * 0.21) * 0.03
        let ripple = mood == .listening ? 0.02 + level * 0.11 : mood == .thinking ? 0.012 : 0
        let breath = 1 + sin(time * 1.1) * 0.006

        let meridians = compact ? 6 : 12
        let parallels = compact ? 3 : 8
        let segments = compact ? 28 : 72
        let width: CGFloat = compact ? 0.8 : 1.3

        func project(latitude: Double, longitude: Double) -> (CGPoint, Bool) {
            // Each point breathes outward a little, and ripples travel over the surface.
            let wave = ripple * sin(latitude * 7 + longitude * 3 + time * 7)
            let r = radius * (1 + wave) * breath
            let cosLat = cos(latitude)
            let x = r * cosLat * sin(longitude + spin)
            let y = r * sin(latitude)
            let z = r * cosLat * cos(longitude + spin)
            let turnedY = y * cos(tilt) - z * sin(tilt)
            let turnedZ = y * sin(tilt) + z * cos(tilt)
            return (CGPoint(x: center.x + x, y: center.y - turnedY), turnedZ >= 0)
        }

        var near = Path()
        var far = Path()

        func trace(_ count: Int, point: (Int) -> (CGPoint, Bool)) {
            var previous: (CGPoint, Bool)?
            for index in 0...count {
                let current = point(index)
                if let last = previous {
                    if last.1 && current.1 {
                        near.move(to: last.0)
                        near.addLine(to: current.0)
                    } else {
                        far.move(to: last.0)
                        far.addLine(to: current.0)
                    }
                }
                previous = current
            }
        }

        for meridian in 0..<meridians {
            let longitude = Double(meridian) / Double(meridians) * .pi * 2
            trace(segments) { step in
                project(latitude: -Double.pi / 2 + Double(step) / Double(segments) * .pi, longitude: longitude)
            }
        }
        for parallel in 1...parallels {
            let latitude = -Double.pi / 2 + Double(parallel) / Double(parallels + 1) * .pi
            trace(segments) { step in
                project(latitude: latitude, longitude: Double(step) / Double(segments) * .pi * 2 - spin)
            }
        }

        context.stroke(far, with: .color(lineColor.opacity(0.28)), lineWidth: width * 0.8)
        context.stroke(near, with: .color(lineColor.opacity(0.92)), lineWidth: width)
        let edge = radius * breath
        context.stroke(Path(ellipseIn: CGRect(x: center.x - edge, y: center.y - edge, width: edge * 2, height: edge * 2)),
                       with: .color(lineColor), lineWidth: width * 1.5)

        // The light at the centre: it breathes, and it answers your voice.
        let pulse = 1 + sin(time * 1.6) * 0.12 + (mood == .listening ? level * 1.3 : 0) + (mood == .thinking ? sin(time * 6) * 0.25 : 0)
        let dot = radius * (compact ? 0.15 : 0.066) * pulse
        var glow = context
        glow.addFilter(.blur(radius: dot * 1.1))
        glow.fill(Path(ellipseIn: CGRect(x: center.x - dot * 1.5, y: center.y - dot * 1.5, width: dot * 3, height: dot * 3)),
                  with: .color(Color(hex: 0xA9DEFF).opacity(0.55)))
        context.fill(Path(ellipseIn: CGRect(x: center.x - dot, y: center.y - dot, width: dot * 2, height: dot * 2)),
                     with: .color(Color(hex: mood == .unavailable ? 0xB9C3CC : 0xC7ECFF)))
    }
}
