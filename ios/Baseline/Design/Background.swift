import SwiftUI

/// The app's full-screen background: flat dark slate with fine film grain.
///
/// The slate is the median colour of the design reference (the same at its top,
/// middle, and bottom), so it's a measurement, not a guess. The launch screen
/// uses the same colour (LaunchBackground), so opening the app doesn't flash.
struct AppBackground: View {
    static let slate = Color(hex: 0x333A3F)

    var body: some View {
        ZStack {
            Self.slate
            Image("Grain")
                .resizable(resizingMode: .tile)
                .blendMode(.overlay)
        }
        .compositingGroup()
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
