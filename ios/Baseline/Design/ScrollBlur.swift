import SwiftUI

/// Where scrolling content blurs and fades as it passes under a pinned header,
/// in screen (global) coordinates.
struct ScrollBlurZone: Equatable, Sendable {
    /// Content below this line is untouched.
    var sharpBelow: CGFloat
    /// Content above this line has the full blur.
    var fullBlurAbove: CGFloat
    /// Content fades out as it approaches this line (just under the status bar).
    var fadeOutAbove: CGFloat

    static let maxRadius: CGFloat = 16

    /// The zone for a header occupying `header` on screen: content is sharp below
    /// the header's bottom edge, fully blurred 20 points into it, and fades out
    /// above its top.
    init(header: CGRect) {
        sharpBelow = header.maxY + 2
        fullBlurAbove = header.maxY - 18
        // Fully gone by the header's bottom edge, so nothing reads through the title.
        fadeOutAbove = header.maxY - 40
    }

    /// Strength from 0 (sharp) to 1 (full blur) at a screen height, eased.
    func strength(at y: CGFloat) -> CGFloat {
        let t = max(0, min(1, (sharpBelow - y) / max(sharpBelow - fullBlurAbove, 1)))
        return t * t * (3 - 2 * t)
    }

    func opacity(at y: CGFloat) -> CGFloat {
        let a = max(0, min(1, (y - fadeOutAbove) / 42))
        return a * a * (3 - 2 * a)
    }
}

extension EnvironmentValues {
    @Entry var scrollBlurZone: ScrollBlurZone?
}

/// How a piece of content is blurred under the header.
enum ScrollBlurTreatment: Sendable {
    /// Per-pixel progressive blur (Metal). The default for display content.
    case progressive
    /// One blur radius for the whole element, chosen from its middle. For views that
    /// contain UIKit-backed controls (text fields, spinners, menus), which can't be
    /// drawn through a shader.
    case uniform
    /// The element blurs its own children (it contains a BlurStack), so it's skipped.
    case handledInside
}

@available(iOS 18.0, *)
extension ContainerValues {
    @Entry var scrollBlurTreatment: ScrollBlurTreatment = .progressive
}

extension View {
    /// Marks this element's blur treatment for the enclosing BlurStack.
    @ViewBuilder
    func scrollBlur(_ treatment: ScrollBlurTreatment) -> some View {
        if #available(iOS 18.0, *) {
            containerValue(\.scrollBlurTreatment, treatment)
        } else {
            self
        }
    }
}

/// A vertical stack whose children blur individually as they scroll under the
/// pinned header. Splitting content into children keeps each blurred layer small.
struct BlurStack<Content: View>: View {
    var spacing: CGFloat
    @ViewBuilder var content: Content

    var body: some View {
        if #available(iOS 18.0, *) {
            VStack(alignment: .leading, spacing: spacing) {
                ForEach(subviews: content) { subview in
                    switch subview.containerValues.scrollBlurTreatment {
                    case .progressive: subview.modifier(ProgressiveScrollBlur())
                    case .uniform: subview.modifier(UniformScrollBlur())
                    case .handledInside: subview
                    }
                }
            }
        } else {
            VStack(alignment: .leading, spacing: spacing) { content }
        }
    }
}

private struct ProgressiveScrollBlur: ViewModifier {
    @Environment(\.scrollBlurZone) private var zone

    func body(content: Content) -> some View {
        if let zone {
            content.visualEffect { effect, proxy in
                let top = proxy.frame(in: .global).minY
                let radius = ScrollBlurZone.maxRadius
                let active = top < zone.sharpBelow
                return effect
                    .layerEffect(
                        ShaderLibrary.progressiveBlur(
                            .float(top), .float(zone.sharpBelow), .float(zone.fullBlurAbove), .float(radius),
                            .float2(1, 0), .float(zone.fadeOutAbove), .float(0)
                        ),
                        maxSampleOffset: CGSize(width: radius, height: 0),
                        isEnabled: active
                    )
                    .layerEffect(
                        ShaderLibrary.progressiveBlur(
                            .float(top), .float(zone.sharpBelow), .float(zone.fullBlurAbove), .float(radius),
                            .float2(0, 1), .float(zone.fadeOutAbove), .float(1)
                        ),
                        maxSampleOffset: CGSize(width: 0, height: radius),
                        isEnabled: active
                    )
            }
        } else {
            content
        }
    }
}

private struct UniformScrollBlur: ViewModifier {
    @Environment(\.scrollBlurZone) private var zone

    func body(content: Content) -> some View {
        if let zone {
            content.visualEffect { effect, proxy in
                let frame = proxy.frame(in: .global)
                return effect
                    .blur(radius: ScrollBlurZone.maxRadius * zone.strength(at: frame.midY))
                    .opacity(zone.opacity(at: frame.midY))
            }
        } else {
            content
        }
    }
}
