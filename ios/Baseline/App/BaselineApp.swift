import SwiftUI

@main
struct BaselineApp: App {
    @State private var session = Session(api: APIClient(baseURL: AppConfig.apiBaseURL), tokenStore: KeychainTokenStore())
    @State private var measurements = MeasurementStore()

    init() {
        Typeface.applyToSystemBars()
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(session)
                .environment(measurements)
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

/// Chooses the top-level screen: welcome, setup, the measurements gate, or the main tabs.
struct RootView: View {
    @Environment(Session.self) private var session
    @Environment(MeasurementStore.self) private var measurements
    /// Setup is a conversation with the coach unless the athlete asks for the forms.
    @State private var usesForms = false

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
                if let account = session.account, measurements.loadedAccount != account.email {
                    LaunchView()  // reading this account's measurements from disk
                } else if let step = setupStep {
                    if usesForms {
                        SetupFlow(startingAt: step)
                    } else {
                        OnboardingConversation { usesForms = true }
                    }
                } else if measurements.current == nil {
                    MeasurementsGate()
                } else {
                    MainTabView()
                }
            }
        }
        .onChange(of: session.account?.email, initial: true) { _, email in
            measurements.load(accountEmail: email)
        }
        .font(Typeface.body)
        .foregroundStyle(.ink)
        .tint(.ink)
    }
}

extension RootView {
    /// The server knows about the profile, sport, and data steps; measurements live
    /// only on this device, so their step is slotted in here when they're missing.
    private var setupStep: SetupStep? {
        guard let step = session.account?.profile.pendingSetupStep else { return nil }
        if step == .data && measurements.current == nil { return .measurements }
        return step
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
