import SwiftUI

@main
struct BaselineApp: App {
    @State private var session = Session(api: APIClient(baseURL: AppConfig.apiBaseURL), tokenStore: KeychainTokenStore())

    init() {
        Typeface.applyToSystemBars()
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(session)
                .task { await session.start() }
        }
    }
}

enum AppConfig {
    /// Set per build configuration with the BASELINE_API_BASE_URL build setting.
    static let apiBaseURL: URL = {
        guard let value = Bundle.main.object(forInfoDictionaryKey: "BaselineAPIBaseURL") as? String,
              let url = URL(string: value), url.scheme != nil else {
            fatalError("BaselineAPIBaseURL is missing from Info.plist. Check the BASELINE_API_BASE_URL build setting.")
        }
        return url
    }()
}

/// Chooses the top-level screen from the session: welcome, setup, or the main tabs.
struct RootView: View {
    @Environment(Session.self) private var session

    var body: some View {
        Group {
            switch session.phase {
            case .launching:
                LaunchView()
            case .unreachable(let message):
                UnreachableView(message: message)
            case .signedOut:
                WelcomeFlow()
            case .signedIn:
                if let step = session.account?.profile.pendingSetupStep {
                    SetupFlow(startingAt: step)
                } else {
                    MainTabView()
                }
            }
        }
        .font(Typeface.body)
        .foregroundStyle(.ink)
        .tint(.ink)
    }
}

private struct LaunchView: View {
    var body: some View {
        VStack(spacing: Spacing.l) {
            Wordmark()
            ProgressView().accessibilityLabel("Loading")
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .pageBackground()
    }
}

private struct UnreachableView: View {
    @Environment(Session.self) private var session
    let message: String

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            Wordmark()
            Spacer()
            Text("Can't connect").font(Typeface.title)
            Text(message).foregroundStyle(.inkMuted)
            Button("Try again") { Task { await session.start() } }
                .buttonStyle(.primary)
            Button("Log out on this device") { Task { await session.logOut() } }
                .buttonStyle(.quiet)
            Spacer()
        }
        .padding(Spacing.l)
        .pageBackground()
    }
}
