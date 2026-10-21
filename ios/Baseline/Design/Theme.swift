import SwiftUI
import UIKit

// Baseline's visual tokens. Change the look of the whole app here.

extension Color {
    init(hex: UInt32) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255
        )
    }
}

extension ShapeStyle where Self == Color {
    /// Warm off-white page background.
    static var paper: Color { Color(hex: 0xFAF9F5) }
    /// Near-white card surface.
    static var surface: Color { Color(hex: 0xFFFEFB) }
    /// Quiet fill for selected cards and notes.
    static var surfaceSunk: Color { Color(hex: 0xF3F1EA) }
    static var rule: Color { Color(hex: 0xE4E1DA) }
    static var ruleStrong: Color { Color(hex: 0xCFCBC1) }
    /// Charcoal text and icons, 17.5:1 on paper.
    static var ink: Color { Color(hex: 0x141413) }
    /// Secondary text, 6.6:1 on paper.
    static var inkMuted: Color { Color(hex: 0x5C5A54) }
    /// Input borders and decoration only (3.4:1); never body text.
    static var inkFaint: Color { Color(hex: 0x8A877F) }
    // Restrained accents for charts and states, each at least 5.8:1 on paper.
    static var sage: Color { Color(hex: 0x4F6652) }
    static var rust: Color { Color(hex: 0x9A4A2E) }
    static var slate: Color { Color(hex: 0x44515F) }
}

/// Baskerville ships with iOS. Each size scales with the person's Dynamic Type setting.
enum Typeface {
    static let family = "Baskerville"
    static let display = Font.custom(family, size: 44, relativeTo: .largeTitle)
    static let title = Font.custom(family, size: 30, relativeTo: .title)
    static let title2 = Font.custom(family, size: 22, relativeTo: .title2)
    static let headline = Font.custom(family, size: 17, relativeTo: .headline).bold()
    static let body = Font.custom(family, size: 17, relativeTo: .body)
    static let lead = Font.custom(family, size: 20, relativeTo: .title3)
    static let callout = Font.custom(family, size: 15, relativeTo: .callout)
    static let label = Font.custom(family, size: 15, relativeTo: .callout).bold()
    static let caption = Font.custom(family, size: 13, relativeTo: .caption)

    /// Navigation and tab bars are UIKit underneath, so they're styled through appearance proxies.
    @MainActor
    static func applyToSystemBars() {
        let ink = UIColor(Color.ink)
        let navigation = UINavigationBarAppearance()
        navigation.configureWithOpaqueBackground()
        navigation.backgroundColor = UIColor(Color.paper)
        navigation.shadowColor = UIColor(Color.rule)
        if let large = UIFont(name: family, size: 34), let inline = UIFont(name: "\(family)-SemiBold", size: 17) {
            navigation.largeTitleTextAttributes = [.font: UIFontMetrics(forTextStyle: .largeTitle).scaledFont(for: large), .foregroundColor: ink]
            navigation.titleTextAttributes = [.font: UIFontMetrics(forTextStyle: .headline).scaledFont(for: inline), .foregroundColor: ink]
        }
        UINavigationBar.appearance().standardAppearance = navigation
        UINavigationBar.appearance().scrollEdgeAppearance = navigation
        UINavigationBar.appearance().compactAppearance = navigation

        if let tabFont = UIFont(name: family, size: 11) {
            UITabBarItem.appearance().setTitleTextAttributes([.font: tabFont], for: .normal)
        }
    }
}

enum Spacing {
    static let xs: CGFloat = 4
    static let s: CGFloat = 8
    static let m: CGFloat = 12
    static let l: CGFloat = 16
    static let xl: CGFloat = 24
    static let xxl: CGFloat = 32
    static let xxxl: CGFloat = 48
}

enum Metrics {
    static let radius: CGFloat = 4
    /// Minimum touch target height.
    static let touch: CGFloat = 48
}

// MARK: - Buttons

struct PrimaryButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Typeface.body)
            .foregroundStyle(.paper)
            .frame(maxWidth: .infinity, minHeight: Metrics.touch)
            .padding(.horizontal, Spacing.xl)
            .background(.ink.opacity(configuration.isPressed ? 0.85 : 1), in: .rect(cornerRadius: Metrics.radius))
            .opacity(isEnabled ? 1 : 0.55)
            .contentShape(.rect)
    }
}

struct SecondaryButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Typeface.body)
            .foregroundStyle(.ink)
            .frame(maxWidth: .infinity, minHeight: Metrics.touch)
            .padding(.horizontal, Spacing.xl)
            .background(configuration.isPressed ? Color.surfaceSunk : Color.clear, in: .rect(cornerRadius: Metrics.radius))
            .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.ink, lineWidth: 1))
            .opacity(isEnabled ? 1 : 0.55)
            .contentShape(.rect)
    }
}

/// A text-like button for secondary choices such as "Back".
struct QuietButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Typeface.body)
            .underline()
            .foregroundStyle(.ink)
            .frame(minHeight: Metrics.touch)
            .opacity(configuration.isPressed ? 0.6 : 1)
            .contentShape(.rect)
    }
}

struct DestructiveButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Typeface.body)
            .foregroundStyle(.rust)
            .frame(maxWidth: .infinity, minHeight: Metrics.touch)
            .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.rust, lineWidth: 1))
            .opacity(isEnabled ? (configuration.isPressed ? 0.7 : 1) : 0.45)
            .contentShape(.rect)
    }
}

extension ButtonStyle where Self == PrimaryButtonStyle {
    static var primary: PrimaryButtonStyle { PrimaryButtonStyle() }
}

extension ButtonStyle where Self == SecondaryButtonStyle {
    static var secondary: SecondaryButtonStyle { SecondaryButtonStyle() }
}

extension ButtonStyle where Self == QuietButtonStyle {
    static var quiet: QuietButtonStyle { QuietButtonStyle() }
}

extension ButtonStyle where Self == DestructiveButtonStyle {
    static var destructive: DestructiveButtonStyle { DestructiveButtonStyle() }
}
