import SwiftUI

/// Three steps after sign-up: about you, sport selection, and data setup.
/// Resumes at the first unfinished step if the app was closed partway through.
struct SetupFlow: View {
    @State private var path: [SetupStep]

    init(startingAt step: SetupStep) {
        let stack: [SetupStep] = switch step {
        case .profile: []
        case .sports: [.sports]
        case .measurements: [.sports, .measurements]
        case .data: [.sports, .measurements, .data]
        }
        _path = State(initialValue: stack)
    }

    var body: some View {
        NavigationStack(path: $path) {
            SetupProfileStep { path.append(.sports) }
                .navigationDestination(for: SetupStep.self) { step in
                    switch step {
                    case .profile: SetupProfileStep { path.append(.sports) }
                    case .sports: SetupSportsStep { path.append(.measurements) }
                    case .measurements: SetupMeasurementsStep { path.append(.data) }
                    case .data: SetupDataStep()
                    }
                }
        }
    }
}

private struct SetupPage<Content: View>: View {
    let step: Int
    var showsBackButton = true
    let title: String
    let intro: String
    @ViewBuilder let content: () -> Content

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HStack(alignment: .firstTextBaseline) {
                    Wordmark()
                    Spacer()
                    Text("Step \(step) of 4").font(Typeface.callout).foregroundStyle(.inkMuted)
                }
                .padding(.bottom, Spacing.l)
                HStack(spacing: Spacing.xs) {
                    ForEach(1...4, id: \.self) { n in
                        Rectangle().fill(n <= step ? Color.ink : Color.rule).frame(height: 3)
                    }
                }
                .accessibilityHidden(true)
                .padding(.bottom, Spacing.xxl)

                Text(title).font(Typeface.title).accessibilityAddTraits(.isHeader).padding(.bottom, Spacing.s)
                Text(intro).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                    .padding(.bottom, Spacing.xxl)
                content()
            }
            .padding(Spacing.l)
        }
        .scrollDismissesKeyboard(.interactively)
        .softTopEdge()
        .pageBackground()
        .navigationBarTitleDisplayMode(.inline)
        .toolbar(showsBackButton ? .automatic : .hidden, for: .navigationBar)
    }
}

private struct SetupProfileStep: View {
    @Environment(Session.self) private var session
    let next: () -> Void

    var body: some View {
        if let profile = session.account?.profile {
            SetupPage(step: 1, showsBackButton: false, title: "About you", intro: "A few details so dates and numbers look right. You can change these later.") {
                ProfileFormView(profile: profile, suggestDefaults: profile.displayName.isEmpty, submitLabel: "Continue", onSaved: next)
            }
        }
    }
}

private struct SetupSportsStep: View {
    @Environment(Session.self) private var session
    let next: () -> Void

    var body: some View {
        if let profile = session.account?.profile {
            SetupPage(step: 2, title: "Choose your sport", intro: "Pick the sport you want to see first. You can add others alongside it.") {
                SportPickerView(profile: profile, submitLabel: "Continue", onSaved: next)
            }
        }
    }
}

private struct SetupMeasurementsStep: View {
    let next: () -> Void

    var body: some View {
        SetupPage(step: 3, title: "Your measurements",
                  intro: "These personalise Baseline's analysis. Answer “Not sure” where you don't know; you can change them later in Profile.") {
            MeasurementsForm(submitLabel: "Continue", onSaved: next)
        }
    }
}

private struct SetupDataStep: View {
    @Environment(Session.self) private var session
    @State private var problem: String?
    @State private var busy = false

    var body: some View {
        SetupPage(step: 4, title: "Bring in your training", intro: "You don't need a device account to use Baseline. Here's what's available today.") {
            VStack(alignment: .leading, spacing: Spacing.xl) {
                DataSourcesView()
                FormAlert(message: problem)
                Button(busy ? "Finishing…" : "Continue to Baseline") { Task { await finish() } }
                    .buttonStyle(.primary)
                    .disabled(busy)
            }
        }
    }

    private func finish() async {
        busy = true
        problem = nil
        do {
            // Once setup is complete, RootView swaps this flow for the main tabs.
            try await session.updateProfile(ProfileChanges(setupComplete: true))
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
            busy = false
        }
    }
}
