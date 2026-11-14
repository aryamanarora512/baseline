import SwiftUI

/// What to do today, where you are in the block, what's next, and one line from your coach.
/// Everything comes from your plan and what you've recorded, and it fits without studying it.
struct TodayScreen: View {
    @Environment(Session.self) private var session
    @Environment(\.scenePhase) private var scenePhase
    @State private var state: TodayState?
    @State private var problem: String?
    @State private var buildingPlan = false
    @State private var selectedBlock: Int?
    @State private var selectedNextBlock: Int?
    @Namespace private var zoom

    private static let margin = Spacing.page

    private var mode: Sky.Mode { state?.mode == "day" ? .day : .night }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.xl) {
                header
                if let state {
                    content(state)
                } else if let problem {
                    FormAlert(message: problem)
                }
            }
            .padding(.horizontal, Self.margin)
            .padding(.top, Spacing.m)
            .padding(.bottom, Spacing.xxxl)
            .frame(maxWidth: .infinity, alignment: .leading)
            .closesWorkoutCallouts(isOpen: selectedBlock != nil || selectedNextBlock != nil) {
                selectedBlock = nil
                selectedNextBlock = nil
            }
        }
        .scrollIndicators(.hidden)
        .background { Sky(mode: mode).animation(.easeInOut(duration: 1.5), value: mode) }
        .toolbar(.hidden, for: .navigationBar)
        .trainingDestinations(zoom: zoom)
        .fullScreenCover(isPresented: $buildingPlan) { PlanSetupFlow { buildingPlan = false } }
        .task(id: session.dataVersion) { await load() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { Task { await load() } }  // the day may have turned over
        }
    }

    /// The date, then one line that fits what today is.
    private var header: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(state?.dateLabel ?? " ").font(Typeface.callout).foregroundStyle(.inkMuted)
                Text(state.map { TodayGreeting.line(for: $0, name: TodayGreeting.firstName(session.account?.profile.displayName)) } ?? " ")
                    .font(Typeface.title)
                    .fixedSize(horizontal: false, vertical: true)
                    .contentTransition(.opacity)
                    .animation(Motion.standard, value: state?.finishedToday?.id)
                    .accessibilityAddTraits(.isHeader)
            }
            Spacer(minLength: 0)
            AddTrainingPlusButton()
        }
    }

    @ViewBuilder
    private func content(_ state: TodayState) -> some View {
        switch state.status {
        case "no_plan":
            PlanPrompt(title: "Build your plan", message: "A few questions, then a week that fits your life.",
                       action: "Get started") { buildingPlan = true }
            NextSessionCard()
        case "finished":
            PlanPrompt(title: "Block finished", message: "Your training stays in Progress. Ready for the next block?",
                       action: "Build next block") { buildingPlan = true }
        default:
            focus(state)
            if let block = state.block, !state.path.isEmpty {
                TrainingPathView(days: state.path, block: block, goal: state.primaryGoal, margin: Self.margin, zoom: zoom)
            }
            if let next = state.upcoming.first {
                upNext(next, isProminent: state.openToday == nil)
            }
            if let insight = state.insight {
                CoachInsightRow(insight: insight)
            }
        }
    }

    // MARK: Today's focus

    @ViewBuilder
    private func focus(_ state: TodayState) -> some View {
        if let open = state.openToday {
            VStack(alignment: .leading, spacing: Spacing.m) {
                focusRow(open, status: nil)
                if open.segments.isEmpty {
                    LiftBars(exercises: open.exercises, height: 30)
                    if let headline = open.headline {
                        Text(headline).font(Typeface.callout).foregroundStyle(.inkMuted)
                    }
                } else {
                    WorkoutShape(segments: open.segments, height: 72, selected: $selectedBlock).id(open.id)
                    WorkoutLegend(segments: open.segments)
                }
            }
            .onChange(of: open.id) { _, _ in selectedBlock = nil }
        } else if let finished = state.finishedToday {
            focusRow(finished, status: finished.state == "skipped" ? "Skipped" : "Done")
        } else {
            HStack(spacing: Spacing.m) {
                Moon(phase: 0.3, size: 30)
                    .frame(width: 32)
                VStack(alignment: .leading, spacing: 1) {
                    Text("Rest day").font(Typeface.title2).accessibilityAddTraits(.isHeader)
                    Text("Nothing planned today.").font(Typeface.callout).foregroundStyle(.inkMuted)
                }
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .combine)
        }
    }

    /// What it is, how long, whether it's done, and the one thing to do about it.
    private func focusRow(_ planned: PlanSession, status: String?) -> some View {
        HStack(spacing: Spacing.m) {
            NavigationLink(value: PlanSessionRoute(session: planned, zoomID: "today-\(planned.id ?? 0)")) {
                HStack(spacing: Spacing.m) {
                    if let sport = SportView(rawValue: planned.sport) {
                        SportIcon(sport: sport, size: 26).frame(width: 32)
                    }
                    VStack(alignment: .leading, spacing: 1) {
                        Text(planned.title).font(Typeface.title2).lineLimit(1).minimumScaleFactor(0.8).accessibilityAddTraits(.isHeader)
                        Text([planned.duration, status].compactMap { $0 }.joined(separator: ", ")).font(Typeface.callout).foregroundStyle(.inkMuted)
                    }
                    Spacer(minLength: 0)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .zoomSource(id: "today-\(planned.id ?? 0)", in: zoom)
            PlanSessionActions(planned: planned, isCompact: true)
        }
    }

    // MARK: Up next

    /// The next session only. Its heading opens it; touching a block reads that block.
    private func upNext(_ next: PlanSession, isProminent: Bool) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            NavigationLink(value: PlanSessionRoute(session: next, zoomID: "next-\(next.id ?? 0)")) {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
                        Text("Up next").font(Typeface.label).foregroundStyle(.inkMuted)
                        Spacer(minLength: Spacing.s)
                        Text([next.dayLabel, next.duration].compactMap { $0 }.joined(separator: ", ")).font(Typeface.callout).foregroundStyle(.inkMuted)
                        Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkFaint).accessibilityHidden(true)
                    }
                    Text(next.title).font(isProminent ? Typeface.title2 : Typeface.headline).accessibilityAddTraits(.isHeader)
                    if next.segments.isEmpty {
                        LiftBars(exercises: next.exercises, height: isProminent ? 34 : 22)
                    }
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint("Shows the full session")
            if !next.segments.isEmpty {
                WorkoutShape(segments: next.segments, height: isProminent ? 56 : 30, selected: $selectedNextBlock).id(next.id)
            }
        }
        .zoomSource(id: "next-\(next.id ?? 0)", in: zoom)
        .onChange(of: next.id) { _, _ in selectedNextBlock = nil }
    }

    private func load() async {
        do {
            let new = try await session.today()
            if state == nil {
                state = new
            } else {
                withAnimation(.smooth(duration: 0.9)) { state = new }
            }
            problem = nil
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }
}

/// An invitation to build a plan, with one action.
struct PlanPrompt: View {
    let title: String
    let message: String
    let action: String
    let start: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Text(title).font(Typeface.title2).accessibilityAddTraits(.isHeader)
            Text(message).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            Button(action, action: start).buttonStyle(.primary).padding(.top, Spacing.xs)
        }
        .card(padding: Spacing.l)
    }
}
