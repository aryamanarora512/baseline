import SwiftUI

/// The app's full-screen background: a warm rust glow at the top fading through
/// dark slate into teal at the bottom, with fine film grain.
///
/// Every value was fitted by least squares to colours sampled from the design
/// reference (mean error about 3/255 per channel), so the stops and glow
/// positions are measurements, not guesses.
struct AppBackground: View {
    private static let base = Gradient(stops: [
        .init(color: Color(hex: 0xD3362E), location: 0.00),
        .init(color: Color(hex: 0x432627), location: 0.18),
        .init(color: Color(hex: 0x17282E), location: 0.32),
        .init(color: Color(hex: 0x1C323A), location: 0.48),
        .init(color: Color(hex: 0x153240), location: 0.68),
        .init(color: Color(hex: 0x236B86), location: 1.00),
    ])
    private static let ember = Color(hex: 0xDE6028)
    private static let tide = Color(hex: 0x48B7E2)

    var body: some View {
        GeometryReader { proxy in
            let width = proxy.size.width
            ZStack {
                LinearGradient(gradient: Self.base, startPoint: .top, endPoint: .bottom)
                RadialGradient(
                    colors: [Self.ember.opacity(0.99), Self.ember.opacity(0)],
                    center: UnitPoint(x: 0.230, y: 0.184), startRadius: 0, endRadius: width * 0.618
                )
                RadialGradient(
                    colors: [Self.tide.opacity(0.37), Self.tide.opacity(0)],
                    center: UnitPoint(x: 1.092, y: 0.790), startRadius: 0, endRadius: width * 0.749
                )
                Image("Grain")
                    .resizable(resizingMode: .tile)
                    .blendMode(.overlay)
            }
            .compositingGroup()
        }
        .ignoresSafeArea()
        .accessibilityHidden(true)
    }
}

extension View {
    /// The gradient background behind a screen's content, edge to edge.
    func pageBackground() -> some View {
        background(AppBackground())
    }

    /// For screens without a navigation bar: content scrolling up passes under a
    /// strip of the same background behind the status bar, fading out just below it.
    func statusBarBackdrop() -> some View {
        overlay(alignment: .top) {
            // The reader sits inside the safe area so it can read the status bar's
            // height; the strip then extends upward over that height.
            GeometryReader { proxy in
                let inset = proxy.safeAreaInsets.top
                AppBackground()
                    .mask(alignment: .top) {
                        LinearGradient(
                            stops: [.init(color: .black, location: 0), .init(color: .black, location: 0.75), .init(color: .clear, location: 1)],
                            startPoint: .top, endPoint: .bottom
                        )
                        .frame(height: inset + 16)
                    }
                    .offset(y: -inset)
            }
            .allowsHitTesting(false)
        }
    }
}

#Preview {
    AppBackground()
}

extension View {
    /// Pins `header` above a scroll view; content scrolls underneath it. From
    /// iOS 18 the content itself blurs progressively (see BlurStack), so the system
    /// edge effect is turned off. On iOS 17 the content fades into the background.
    @ViewBuilder
    func pinnedHeader(@ViewBuilder _ header: () -> some View) -> some View {
        if #available(iOS 26.0, *) {
            self
                .safeAreaBar(edge: .top, spacing: 0, content: header)
                .scrollEdgeEffectHidden(true, for: .top)
        } else if #available(iOS 18.0, *) {
            self.safeAreaInset(edge: .top, spacing: 0, content: header)
        } else {
            self.safeAreaInset(edge: .top, spacing: 0) {
                header().background {
                    AppBackground().mask {
                        LinearGradient(stops: [.init(color: .black, location: 0), .init(color: .black, location: 0.8), .init(color: .clear, location: 1)],
                                       startPoint: .top, endPoint: .bottom)
                    }
                }
            }
        }
    }

    /// For scroll views with no pinned header: content fades out under a strip of
    /// the background behind the status bar (the system's soft edge alone is too
    /// faint there to keep text off the clock). Under a navigation bar, iOS 26's
    /// soft scroll edge blur takes over.
    @ViewBuilder
    func softTopEdge() -> some View {
        if #available(iOS 26.0, *) {
            self.scrollEdgeEffectStyle(.soft, for: .top).statusBarBackdrop()
        } else {
            self.statusBarBackdrop()
        }
    }

    /// Distance the content has scrolled from the top (iOS 18 and later; 0 before that).
    @ViewBuilder
    func trackScrollOffset(_ offset: Binding<CGFloat>) -> some View {
        if #available(iOS 18.0, *) {
            self.onScrollGeometryChange(for: CGFloat.self, of: { $0.contentOffset.y + $0.contentInsets.top }) { _, new in
                offset.wrappedValue = new
            }
        } else {
            self
        }
    }
}
