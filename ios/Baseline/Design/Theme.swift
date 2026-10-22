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

// Colours sampled from the design reference. Text sits on the dark gradient in
// Design/Background.swift, so foreground colours are warm white at different opacities.
extension ShapeStyle where Self == Color {
    /// Primary text and icons: warm white.
    static var ink: Color { Color(hex: 0xFFFBF4) }
    /// Secondary text.
    static var inkMuted: Color { Color(hex: 0xFFFBF4).opacity(0.8) }
    /// Input borders and decoration; never body text.
    static var inkFaint: Color { Color(hex: 0xFFFBF4).opacity(0.55) }
    /// Fill for selected chips and primary buttons.
    static var cream: Color { Color(hex: 0xF9EEE2) }
    /// Text on cream.
    static var onCream: Color { Color(hex: 0x141413) }
    /// Translucent card and input fill.
    static var surface: Color { Color.white.opacity(0.08) }
    /// Slightly stronger fill for selected cards.
    static var surfaceRaised: Color { Color.white.opacity(0.14) }
    static var rule: Color { Color.white.opacity(0.16) }
    static var ruleStrong: Color { Color.white.opacity(0.32) }
    static var cardBorder: Color { Color.white.opacity(0.4) }
    /// Outline of unselected chips.
    static var chipBorder: Color { Color(hex: 0xFFFBF4).opacity(0.75) }
    /// Chart line, area, and selected point.
    static var chartLine: Color { Color(hex: 0xF28A35) }
    /// Centre of unselected chart points.
    static var chartPoint: Color { Color(hex: 0x143D63) }
    /// Errors and destructive actions (light coral, readable on the dark gradient).
    static var danger: Color { Color(hex: 0xFFA98C) }
    /// Informational notes.
    static var info: Color { Color(hex: 0x9CCFE6) }
}

/// Baskerville ships with iOS. Each size scales with the person's Dynamic Type setting.
enum Typeface {
    static let family = "Baskerville"
    static let display = Font.custom(family, size: 44, relativeTo: .largeTitle)
    static let title = Font.custom(family, size: 30, relativeTo: .title)
    /// The large headline number on Progress.
    static let figure = Font.custom(family, size: 32, relativeTo: .title)
    static let title2 = Font.custom(family, size: 22, relativeTo: .title2)
    static let headline = Font.custom(family, size: 17, relativeTo: .headline).bold()
    static let body = Font.custom(family, size: 17, relativeTo: .body)
    static let lead = Font.custom(family, size: 20, relativeTo: .title3)
    static let callout = Font.custom(family, size: 15, relativeTo: .callout)
    static let label = Font.custom(family, size: 15, relativeTo: .callout).bold()
    static let caption = Font.custom(family, size: 13, relativeTo: .caption)
    static let axis = Font.custom(family, size: 14, relativeTo: .caption)

    /// Navigation and tab bars are UIKit underneath, so they're styled through appearance proxies.
    @MainActor
    static func applyToSystemBars() {
        let ink = UIColor(Color.ink)
        // Transparent over the gradient at rest; the system blur appears once content scrolls under it.
        let atRest = UINavigationBarAppearance()
        atRest.configureWithTransparentBackground()
        let scrolled = UINavigationBarAppearance()
        scrolled.configureWithDefaultBackground()
        for appearance in [atRest, scrolled] {
            if let large = UIFont(name: family, size: 34), let inline = UIFont(name: "\(family)-SemiBold", size: 17) {
                appearance.largeTitleTextAttributes = [.font: UIFontMetrics(forTextStyle: .largeTitle).scaledFont(for: large), .foregroundColor: ink]
                appearance.titleTextAttributes = [.font: UIFontMetrics(forTextStyle: .headline).scaledFont(for: inline), .foregroundColor: ink]
            }
        }
        // iOS 26 blurs content progressively under a transparent bar (the soft scroll
        // edge effect), so the bar stays transparent; earlier versions get a blurred bar.
        let underContent: UINavigationBarAppearance
        if #available(iOS 26.0, *) { underContent = atRest } else { underContent = scrolled }
        UINavigationBar.appearance().standardAppearance = underContent
        UINavigationBar.appearance().compactAppearance = underContent
        UINavigationBar.appearance().scrollEdgeAppearance = atRest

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
    static let cardRadius: CGFloat = 6
    /// Minimum touch target height.
    static let touch: CGFloat = 48
}

// MARK: - Buttons

struct PrimaryButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Typeface.body)
            .foregroundStyle(.onCream)
            .frame(maxWidth: .infinity, minHeight: Metrics.touch)
            .padding(.horizontal, Spacing.xl)
            .background(.cream.opacity(configuration.isPressed ? 0.85 : 1), in: .rect(cornerRadius: Metrics.radius))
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
            .background(configuration.isPressed ? Color.surfaceRaised : Color.clear, in: .rect(cornerRadius: Metrics.radius))
            .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.chipBorder, lineWidth: 1))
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
            .foregroundStyle(.danger)
            .frame(maxWidth: .infinity, minHeight: Metrics.touch)
            .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.danger, lineWidth: 1))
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
