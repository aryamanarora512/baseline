import SwiftUI

/// The first thing you see. Day while there's training left to do; night once it's done,
/// or on a rest day, with a moon that fills as the week does. Nothing here needs studying.
struct TodayScreen: View {
    @Environment(Session.self) private var session
    @Environment(\.scenePhase) private var scenePhase
    @State private var state: TodayState?
    @State private var problem: String?
    @State private var buildingPlan = false
    @State private var selectedBlock: Int?

    private var mode: Sky.Mode { state?.mode == "day" ? .day : .night }
    private var isWarm: Bool { state?.isHeroToday == true && state?.hero?.intensity == "hard" }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.l + 2) {
                header
                if let state {
                    content(state)
                } else if let problem {
                    FormAlert(message: problem)
                }
            }
            .padding(.horizontal, Spacing.l)
            .padding(.top, Spacing.m)
            .padding(.bottom, Spacing.xxxl)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollIndicators(.hidden)
        .background { Sky(mode: mode, warm: isWarm).animation(.easeInOut(duration: 1.5), value: mode) }
        .toolbar(.hidden, for: .navigationBar)
        .trainingDestinations()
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
            ready(state)
        }
    }

    @ViewBuilder
    private func ready(_ state: TodayState) -> some View {
        focus(state)
        if !state.isHeroToday {
            moonRows(state).transition(.opacity.combined(with: .offset(y: 28)))
        }
        if let hero = state.hero {
            heroSection(hero, isToday: state.isHeroToday)
        }
        if state.isHeroToday {
            weekRows(state)
        }
        if let prompt = state.coachPrompt {
            CoachPrompt(prompt: prompt, observation: state.observation?.text)
        }
    }

    // MARK: Today's focus

    private func focus(_ state: TodayState) -> some View {
        let finished = state.sessions.filter { $0.state != "today" }
        return VStack(alignment: .leading, spacing: Spacing.s) {
            Eyebrow("Today's focus")
            if let open = state.sessions.first(where: { $0.state == "today" }) {
                NavigationLink(value: PlanSessionRoute(session: open)) {
                    FocusRow(sport: open.sport, title: open.title, detail: open.duration, chevron: true)
                }
                .buttonStyle(.plain)
            } else if let done = finished.first {
                NavigationLink(value: PlanSessionRoute(session: done)) {
                    FocusRow(sport: done.sport, title: done.title, detail: done.duration, chevron: true)
                }
                .buttonStyle(.plain)
                PlanSessionActions(planned: done)
            } else {
                FocusRow(sport: nil, title: "Rest day", detail: "No session scheduled.", chevron: false)
            }
        }
    }

    /// The week as a moon, with the lines passing behind it.
    private func moonRows(_ state: TodayState) -> some View {
        let week = state.week
        return ZStack {
            VStack(spacing: 0) {
                Rectangle().fill(.hairline).frame(height: 1)
                InstrumentRow(label: "Done", value: week.map { "\($0.done) of \($0.planned)" } ?? "—")
                InstrumentRow(label: "Left", value: week?.leftLabel ?? "All done")
                InstrumentRow(label: "Block", value: state.block.map { "Week \($0.week) of \($0.of)" } ?? "—")
            }
            Moon(phase: week?.phase ?? 0, size: 92)
                .animation(.smooth(duration: 1.6), value: week?.phase)
        }
        .accessibilityElement(children: .combine)
    }

    /// While there's training to do, the week stays in a line or two.
    private func weekRows(_ state: TodayState) -> some View {
        VStack(spacing: 0) {
            Rectangle().fill(.hairline).frame(height: 1)
            HStack {
                Text("THIS WEEK").font(Typeface.caption).tracking(1.4).foregroundStyle(.inkMuted)
                Spacer()
                Moon(phase: state.week?.phase ?? 0, size: 16)
                Text(state.week.map { "\($0.done) OF \($0.planned)" } ?? "—").font(Typeface.caption).tracking(1.1).monospacedDigit()
            }
            .frame(height: 44)
            .overlay(alignment: .bottom) { Rectangle().fill(.hairline).frame(height: 1) }
            .accessibilityElement(children: .combine)
            if let next = state.upcoming.first {
                NavigationLink(value: PlanSessionRoute(session: next)) {
                    HStack {
                        Text("NEXT").font(Typeface.caption).tracking(1.4).foregroundStyle(.inkMuted)
                        Spacer()
                        Text("\(next.title) · \(next.dayLabel ?? "")".uppercased()).font(Typeface.caption).tracking(1.1)
                        Image(systemName: "chevron.right").font(.caption2.weight(.semibold)).foregroundStyle(.inkFaint)
                    }
                    .frame(height: 44)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .overlay(alignment: .bottom) { Rectangle().fill(.hairline).frame(height: 1) }
            }
        }
    }

    // MARK: The big shape

    @ViewBuilder
    private func heroSection(_ hero: PlanSession, isToday: Bool) -> some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            if !isToday {
                HStack(alignment: .firstTextBaseline) {
                    Eyebrow("Up next · \(hero.dayLabel ?? "")")
                    Spacer()
                    Text(hero.duration.uppercased()).font(Typeface.callout).tracking(1.2).foregroundStyle(.inkMuted)
                }
                NavigationLink(value: PlanSessionRoute(session: hero)) {
                    Text(hero.title).font(Typeface.title2).frame(maxWidth: .infinity, alignment: .leading).contentShape(.rect)
                }
                .buttonStyle(.plain)
            }
            if hero.segments.isEmpty {
                LiftList(exercises: hero.exercises)
                if let cue = hero.cue, isToday {
                    Text(cue).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                }
            } else {
                WorkoutShape(segments: hero.segments, height: isToday ? 168 : 96, selected: $selectedBlock)
                    .id(hero.id)
                WorkoutLegend(segments: hero.segments, selected: selectedBlock)
            }
            if isToday {
                PlanSessionActions(planned: hero)
            }
        }
        .onChange(of: hero.id) { _, _ in selectedBlock = nil }
    }

    private func load() async {
        do {
            let new = try await session.today()
            if state == nil {
                state = new
            } else {
                withAnimation(.smooth(duration: 1.0)) { state = new }
            }
            problem = nil
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }
}

/// An icon tile, a title, and a short line.
private struct FocusRow: View {
    let sport: String?
    let title: String
    let detail: String
    let chevron: Bool

    var body: some View {
        HStack(spacing: Spacing.m) {
            Group {
                if let sport, let view = SportView(rawValue: sport) {
                    SportIcon(sport: view, size: 30)
                } else {
                    Image(systemName: "moon.stars").font(.system(size: 22)).foregroundStyle(.ice).accessibilityHidden(true)
                }
            }
            .frame(width: 52, height: 52)
            .background(Color.white.opacity(0.1), in: .rect(cornerRadius: 14))
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(Typeface.title2).accessibilityAddTraits(.isHeader)
                Text(detail).font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            Spacer(minLength: 0)
            if chevron {
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkFaint)
            }
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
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
