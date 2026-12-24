import SwiftUI

@main
struct BaselineApp: App {
    @State private var session = Session(api: APIClient(baseURL: AppConfig.apiBaseURL), tokenStore: AppConfig.tokenStore)
    @State private var measurements = MeasurementStore()

    init() {
        Typeface.applyToSystemBars()
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(session)
                .environment(measurements)
                .task {
                    #if targetEnvironment(macCatalyst)
                    await MacServer.shared.untilReady()
                    #endif
                    await session.start()
                }
                #if targetEnvironment(macCatalyst)
                .phoneShapedWindow()
                #endif
        }
        #if targetEnvironment(macCatalyst)
        .commands { MacCommands(session: session, measurements: measurements) }
        #endif
    }
}

@MainActor
enum AppConfig {
    /// Set per build configuration with the BASELINE_API_BASE_URL build setting.
    /// The Mac app runs its own server, inside the app (Mac/MacServer.swift).
    static let apiBaseURL: URL = {
        #if targetEnvironment(macCatalyst)
        return MacServer.shared.baseURL
        #else
        guard let value = Bundle.main.object(forInfoDictionaryKey: "BaselineAPIBaseURL") as? String,
              let url = URL(string: value), url.scheme != nil else {
            fatalError("BaselineAPIBaseURL is missing from Info.plist. Check the BASELINE_API_BASE_URL build setting.")
        }
        return url
        #endif
    }()

    static var tokenStore: TokenStore {
        #if targetEnvironment(macCatalyst)
        FileTokenStore()
        #else
        KeychainTokenStore()
        #endif
    }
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
