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
    @Namespace private var zoom

    private static let margin: CGFloat = 22

    private var mode: Sky.Mode { state?.mode == "day" ? .day : .night }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.l + 4) {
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
        .sensoryFeedback(.success, trigger: state?.week?.done) { old, new in
            guard let old, let new else { return false }
            return new > old
        }
    }

    private var header: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(state?.dateLabel ?? " ").font(Typeface.caption).tracking(1.4).foregroundStyle(.inkMuted)
                Text("Your day.").font(.custom(Typeface.family, size: 32, relativeTo: .largeTitle).weight(.semibold))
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
                focusRow(open, status: "Planned")
                if open.segments.isEmpty {
                    LiftBars(exercises: open.exercises, height: 30)
                    if let headline = open.headline {
                        Text(headline).font(Typeface.callout).foregroundStyle(.inkMuted)
                    }
                } else {
                    WorkoutShape(segments: open.segments, height: 72, selected: $selectedBlock).id(open.id)
                    WorkoutLegend(segments: open.segments, selected: selectedBlock)
                }
            }
            .onChange(of: open.id) { _, _ in selectedBlock = nil }
        } else if let finished = state.finishedToday {
            focusRow(finished, status: finished.state == "skipped" ? "Skipped" : "Done")
        } else {
            HStack(spacing: Spacing.m) {
                Moon(phase: 0.3, size: 30)
                    .frame(width: 44, height: 44)
                    .background(Color.white.opacity(0.07), in: .rect(cornerRadius: 12))
                VStack(alignment: .leading, spacing: 1) {
                    Text("Rest day").font(Typeface.title2).accessibilityAddTraits(.isHeader)
                    Text("Nothing planned today.").font(Typeface.callout).foregroundStyle(.inkMuted)
                }
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .combine)
        }
    }

    /// What it is, how long, how it's going, and the one thing to do about it.
    private func focusRow(_ planned: PlanSession, status: String) -> some View {
        HStack(spacing: Spacing.m) {
            NavigationLink(value: PlanSessionRoute(session: planned, zoomID: "today-\(planned.id ?? 0)")) {
                HStack(spacing: Spacing.m) {
                    if let sport = SportView(rawValue: planned.sport) {
                        SportIcon(sport: sport, size: 26)
                            .frame(width: 44, height: 44)
                            .background(Color.white.opacity(0.07), in: .rect(cornerRadius: 12))
                    }
                    VStack(alignment: .leading, spacing: 1) {
                        Text(planned.title).font(Typeface.title2).lineLimit(1).minimumScaleFactor(0.8).accessibilityAddTraits(.isHeader)
                        Text("\(planned.duration) · \(status)").font(Typeface.callout).foregroundStyle(.inkMuted)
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

    /// The next session only. The whole section opens it.
    private func upNext(_ next: PlanSession, isProminent: Bool) -> some View {
        NavigationLink(value: PlanSessionRoute(session: next, zoomID: "next-\(next.id ?? 0)")) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
                    Text("UP NEXT").font(Typeface.caption).tracking(1.3).foregroundStyle(.inkMuted)
                    Spacer(minLength: Spacing.s)
                    Text("\(next.dayLabel ?? "") · \(next.duration)").font(Typeface.callout).foregroundStyle(.inkMuted)
                    Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkFaint).accessibilityHidden(true)
                }
                Text(next.title).font(isProminent ? Typeface.title2 : Typeface.headline).accessibilityAddTraits(.isHeader)
                if next.segments.isEmpty {
                    LiftBars(exercises: next.exercises, height: isProminent ? 34 : 22)
                } else {
                    WorkoutShape(segments: next.segments, height: isProminent ? 56 : 30, isInteractive: false).id(next.id)
                }
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .zoomSource(id: "next-\(next.id ?? 0)", in: zoom)
        .accessibilityHint("Shows the full session")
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
