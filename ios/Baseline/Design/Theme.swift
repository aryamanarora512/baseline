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
    static var chartLine: Color { Color(hex: 0xE58B75) }  // soft coral
    /// Centre of unselected chart points.
    static var chartPoint: Color { Color(hex: 0x143D63) }
    /// Errors and destructive actions (light coral, readable on the dark gradient).
    static var danger: Color { Color(hex: 0xFFA98C) }
    /// Informational notes.
    static var info: Color { Color(hex: 0x9CCFE6) }
    /// Blue action buttons (the arrows on Training zones), sampled from the design.
    static var action: Color { Color(hex: 0x509DC9) }
    /// Controlled blocks in a workout, and the coach's sphere.
    static var ice: Color { Color(hex: 0x8DB4D2) }
    /// The thin line everything in Today rests on.
    static var hairline: Color { Color.white.opacity(0.14) }
}

/// One colour per sport, everywhere a sport is colour-coded (the constellation,
/// triathlon balance). Chosen to stay distinct on the slate background; colour is
/// never the only cue, so every use also has a label.
enum SportColor {
    static func of(_ sport: String?) -> Color {
        switch sport {
        case "cycling": Color(hex: 0xE58B75)   // coral, the chart colour
        case "running": Color(hex: 0x6FD3A7)   // mint
        case "swimming": Color(hex: 0x6CB4E6)  // sky
        case "strength": Color(hex: 0xC3A2F2)  // lavender
        default: Color.ink.opacity(0.5)
        }
    }

    static func label(_ sport: String) -> String {
        switch sport {
        case "cycling": "Ride"
        case "running": "Run"
        case "swimming": "Swim"
        case "strength": "Lift"
        default: sport.capitalized
        }
    }
}

/// Inter, bundled in Design/Fonts (SIL Open Font License). It's one variable font,
/// so `.weight()` picks any weight. Each size scales with Dynamic Type. Inter is
/// larger than Baskerville at the same point size (a much taller x-height), so
/// these sizes run a little smaller than the old ones.
enum Typeface {
    static let family = "Inter"
    static let display = Font.custom(family, size: 40, relativeTo: .largeTitle).weight(.medium)
    static let title = Font.custom(family, size: 28, relativeTo: .title).weight(.medium)
    /// The large headline number on Progress.
    static let figure = Font.custom(family, size: 30, relativeTo: .title).weight(.medium)
    static let title2 = Font.custom(family, size: 20, relativeTo: .title2).weight(.medium)
    static let headline = Font.custom(family, size: 16, relativeTo: .headline).weight(.semibold)
    static let body = Font.custom(family, size: 16, relativeTo: .body)
    static let lead = Font.custom(family, size: 18, relativeTo: .title3)
    static let callout = Font.custom(family, size: 14, relativeTo: .callout)
    static let label = Font.custom(family, size: 14, relativeTo: .callout).weight(.semibold)
    static let caption = Font.custom(family, size: 12, relativeTo: .caption)
    static let axis = Font.custom(family, size: 12, relativeTo: .caption)
    /// Tiny labels inside dense charts, such as weekday letters. Never for sentences.
    static let small = Font.custom(family, size: 11, relativeTo: .caption2).weight(.medium)
    /// Tab bar labels.
    static let tab = Font.custom(family, size: 12, relativeTo: .caption2).weight(.medium)

    /// A UIKit Inter at a weight; the variable font has no separate file per weight.
    static func uiFont(size: CGFloat, weight: UIFont.Weight) -> UIFont {
        let descriptor = UIFontDescriptor(fontAttributes: [
            .family: family,
            .traits: [UIFontDescriptor.TraitKey.weight: weight],
        ])
        return UIFont(descriptor: descriptor, size: size)
    }

    /// Navigation and tab bars are UIKit underneath, so they're styled through appearance proxies.
    @MainActor
    static func applyToSystemBars() {
        let ink = UIColor(Color.ink)
        // Transparent over the background at rest; the system blur appears once content scrolls under it.
        let atRest = UINavigationBarAppearance()
        atRest.configureWithTransparentBackground()
        let scrolled = UINavigationBarAppearance()
        scrolled.configureWithDefaultBackground()
        let large = uiFont(size: 32, weight: .medium)
        let inline = uiFont(size: 16, weight: .semibold)
        for appearance in [atRest, scrolled] {
            appearance.largeTitleTextAttributes = [.font: UIFontMetrics(forTextStyle: .largeTitle).scaledFont(for: large), .foregroundColor: ink]
            appearance.titleTextAttributes = [.font: UIFontMetrics(forTextStyle: .headline).scaledFont(for: inline), .foregroundColor: ink]
        }
        // iOS 26 blurs content progressively under a transparent bar (the soft scroll
        // edge effect), so the bar stays transparent; earlier versions get a blurred bar.
        let underContent: UINavigationBarAppearance
        if #available(iOS 26.0, *) { underContent = atRest } else { underContent = scrolled }
        UINavigationBar.appearance().standardAppearance = underContent
        UINavigationBar.appearance().compactAppearance = underContent
        UINavigationBar.appearance().scrollEdgeAppearance = atRest

        UITabBarItem.appearance().setTitleTextAttributes([.font: uiFont(size: 11, weight: .medium)], for: .normal)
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
    /// The left and right margin of every screen.
    static let page: CGFloat = 20
}

/// Radius by role: form controls are nearly square, surfaces that hold content are softer,
/// and things that float (the tab bar, the coach, small pill actions) are fully round.
enum Metrics {
    /// Buttons, fields, and chips.
    static let radius: CGFloat = 4
    /// Cards, callouts, and anything else that holds content.
    static let cardRadius: CGFloat = 12
    /// Minimum touch target height.
    static let touch: CGFloat = 48
}

/// One motion language. Nothing overshoots, and motion answers something the person did
/// (a tap, a save, a reply arriving), except the first draw of a screen.
enum Motion {
    /// Selection and small state changes.
    static let quick = Animation.snappy(duration: 0.18)
    /// Things appearing, moving, or changing size.
    static let standard = Animation.smooth(duration: 0.35)
    /// A screen's first draw: lines and blocks rising into place.
    static let entrance = Animation.smooth(duration: 0.55)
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
