import SwiftUI

/// The coach, drawn as a frosted glass lamp with a warm light inside. It holds still unless
/// the coach is doing something: it brightens under your finger, follows your voice while
/// listening, and breathes slowly while working out a reply.
struct CoachLamp: View {
    enum Mood: Equatable { case idle, listening, thinking, unavailable }

    var mood: Mood = .idle
    /// Microphone level, 0 to 1, while listening.
    var level: Double = 0
    var size: CGFloat = 220
    /// Brighter while a finger is on it.
    var isPressed = false

    @State private var breathing = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// The light behind the glass, warm white at the centre.
    static let light = Color(hex: 0xFFF7E6)
    /// The glass toward its edge, where the light turns amber.
    static let glass = Color(hex: 0xF4D9A2)
    /// The glow the lamp throws onto what's around it.
    static let glow = Color(hex: 0xFFC56E)

    /// How strongly it glows, 0 to 1.
    private var strength: Double {
        switch mood {
        case .unavailable: 0.2
        case .idle: isPressed ? 1 : 0.62
        case .listening: 0.6 + min(max(level, 0), 1) * 0.4
        case .thinking: breathing ? 0.95 : 0.5
        }
    }

    var body: some View {
        ZStack {
            Circle()
                .fill(RadialGradient(colors: [Self.glow.opacity(0.42 * strength), Self.glow.opacity(0.12 * strength), .clear],
                                     center: .center, startRadius: size * 0.35, endRadius: size * 0.8))
                .frame(width: size * 1.6, height: size * 1.6)
                .allowsHitTesting(false)
            Circle()
                .fill(RadialGradient(colors: [Self.light, Color(hex: 0xFCEFD6), Self.glass],
                                     center: UnitPoint(x: 0.46, y: 0.4), startRadius: 0, endRadius: size * 0.62))
                .overlay {
                    // The lower half of the glass sits a little in its own shadow.
                    Circle().fill(LinearGradient(colors: [.clear, Color(hex: 0xB9873F).opacity(0.22)],
                                                 startPoint: UnitPoint(x: 0.5, y: 0.45), endPoint: .bottom))
                }
                .saturation(mood == .unavailable ? 0.25 : 1)
                .brightness(mood == .unavailable ? -0.25 : (isPressed ? 0.04 : 0))
                .frame(width: size, height: size)
                .shadow(color: Self.glow.opacity(0.55 * strength), radius: size * 0.18)
        }
        .frame(width: size, height: size)
        .animation(.easeOut(duration: 0.12), value: level)
        .animation(Motion.quick, value: isPressed)
        .animation(Motion.standard, value: mood)
        .onAppear { breathe() }
        .onChange(of: mood) { _, _ in breathe() }
        .onChange(of: reduceMotion) { _, _ in breathe() }
        .accessibilityHidden(true)
    }

    /// Only while the coach is working, and never when motion is reduced.
    private func breathe() {
        if mood == .thinking && !reduceMotion {
            withAnimation(.easeInOut(duration: 1.2).repeatForever(autoreverses: true)) { breathing = true }
        } else {
            withAnimation(Motion.standard) { breathing = false }
        }
    }
}

/// A small lamp to mark something the coach said, such as its line on Today.
struct CoachLampDot: View {
    var size: CGFloat = 10

    var body: some View {
        Circle()
            .fill(RadialGradient(colors: [CoachLamp.light, CoachLamp.glass], center: .center, startRadius: 0, endRadius: size * 0.6))
            .frame(width: size, height: size)
            .shadow(color: CoachLamp.glow.opacity(0.7), radius: size * 0.5)
            .accessibilityHidden(true)
    }
}
