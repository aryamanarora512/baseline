import SwiftUI

/// The training plan, one week at a time.
struct PlanScreen: View {
    @Environment(Session.self) private var session
    @State private var start: String?
    @State private var state: PlanWeekState?
    @State private var problem: String?
    @State private var buildingPlan = false
    @State private var moveProposal: CoachProposal?
    @State private var moveMessage: String?
    @State private var undoing = false
    @AppStorage("plan.movedOnce") private var movedOnce = false

    var body: some View {
        Page(title: "Plan") {
            if let plan = state?.plan, let week = state?.week {
                ready(plan, week)
            } else if state != nil {
                PlanPrompt(title: "No plan yet", message: "A few questions, then a week that fits your life.",
                           action: "Get started") { buildingPlan = true }
            } else if let problem {
                FormAlert(message: problem)
            } else {
                Text("Loading…").foregroundStyle(.inkMuted)
            }
        }
        .trainingDestinations()
        .fullScreenCover(isPresented: $buildingPlan) { PlanSetupFlow { buildingPlan = false } }
        .sheet(item: $moveProposal) { proposal in
            ScrollView {
                ProposalView(proposal: proposal, onDecline: { moveProposal = nil }).padding(Spacing.l)
            }
            .presentationDetents([.medium, .large])
            .presentationBackground(Color(hex: 0x1B2730))
            .environment(session)  // as in MainTabs: on a Mac a sheet with no NavigationStack opens without it
        }
        .task(id: "\(start ?? "now")-\(session.dataVersion)") { await load() }
    }

    @ViewBuilder
    private func ready(_ plan: PlanWeekState.Plan, _ week: PlanWeekState.Week) -> some View {
        BlurStack(spacing: Spacing.m) {
            WeekHeader(week: week) { start = $0 }
            WeekBoard(days: week.days.map(WeekBoard.Day.init), blocks: Self.blocks(week), scaleMinutes: Self.scale(week),
                      onDrop: { id, day in drop(id, onDay: day, in: week) })
                .scrollBlur(.uniform)
            if !movedOnce {
                Text("Hold a block and drag it to move a session.").font(Typeface.caption).foregroundStyle(.inkMuted)
            }
        }
        .scrollBlur(.handledInside)
        FormAlert(message: moveMessage, tone: .info)
        if week.recoveryWeek {
            Text("Lighter week. Shorter sessions, nothing hard.").font(Typeface.callout).foregroundStyle(.info)
        }
        let sessions = week.days.flatMap { day in day.sessions.map { (day, $0) } }
        if sessions.isEmpty {
            Text("Nothing planned this week.").foregroundStyle(.inkMuted)
        } else {
            VStack(alignment: .leading, spacing: 0) {
                Rule()
                ForEach(sessions, id: \.1.id) { day, planned in
                    NavigationLink(value: PlanSessionRoute(session: planned)) {
                        PlanSessionRow(session: planned, label: "\(day.name.prefix(3)) \(day.dayNumber)")
                    }
                    .buttonStyle(.plain)
                    Rule()
                }
            }
        }
        if let change = state?.lastChange {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                Text(change.explanation).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Button("Undo") { Task { await undo(change.id) } }.buttonStyle(.plain).font(Typeface.label).disabled(undoing)
            }
        }
        PlanBasis(plan: plan)
        Button("Change goals or days") { buildingPlan = true }.buttonStyle(.secondary)
    }

    private static func blocks(_ week: PlanWeekState.Week) -> [WeekBoard.Block] {
        week.days.enumerated().flatMap { index, day in
            day.sessions.compactMap { planned in
                planned.id.map {
                    WeekBoard.Block(id: $0, day: index, minutes: planned.minutes, sport: planned.sport, state: planned.state ?? "upcoming",
                                    canMove: planned.state == "today" || planned.state == "upcoming")
                }
            }
        }
    }

    private static func scale(_ week: PlanWeekState.Week) -> Int {
        max(60, week.days.flatMap(\.sessions).map(\.minutes).max() ?? 60)
    }

    /// Dragging asks the same engine as talking does, and gets the same approval.
    private func drop(_ id: Int, onDay index: Int, in week: PlanWeekState.Week) {
        guard week.days.indices.contains(index) else { return }
        movedOnce = true
        moveMessage = nil
        Task {
            do {
                let reply = try await session.proposeMove(sessionID: id, to: week.days[index].date)
                if let proposal = reply.proposal {
                    moveProposal = proposal
                } else {
                    moveMessage = reply.reply
                }
            } catch {
                moveMessage = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }

    private func undo(_ id: Int) async {
        undoing = true
        do {
            _ = try await session.undoProposal(id: id)
        } catch {
            moveMessage = (error as? APIError ?? .unreachable).errorDescription
        }
        undoing = false
    }

    private func load() async {
        do {
            state = try await session.planWeek(start: start)
            problem = nil
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }
}

private struct WeekHeader: View {
    let week: PlanWeekState.Week
    let select: (String) -> Void

    /// Time not planned isn't a shortfall, so it's called free.
    private var summary: String {
        week.freeLabel.map { "\(week.plannedLabel) planned · \($0) free" } ?? "\(week.plannedLabel) planned"
    }

    var body: some View {
        HStack(spacing: Spacing.s) {
            step("chevron.left", to: week.previous, label: "Previous week")
            VStack(spacing: 1) {
                Text(week.title).font(Typeface.headline).contentTransition(.opacity)
                Text(summary).font(Typeface.caption).foregroundStyle(.inkMuted).monospacedDigit()
            }
            .frame(maxWidth: .infinity)
            .accessibilityElement(children: .combine)
            step("chevron.right", to: week.next, label: "Next week")
        }
    }

    private func step(_ symbol: String, to target: String?, label: String) -> some View {
        Button { if let target { select(target) } } label: {
            Image(systemName: symbol).font(.system(size: 15, weight: .semibold))
                .frame(width: Metrics.touch, height: 36).contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(target == nil)
        .opacity(target == nil ? 0.25 : 1)
        .accessibilityLabel(label)
    }
}

/// What the plan assumed and left out, one tap away.
private struct PlanBasis: View {
    let plan: PlanWeekState.Plan
    @State private var open = false

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Button { withAnimation(.snappy(duration: 0.2)) { open.toggle() } } label: {
                HStack {
                    Text("What this plan assumes").font(Typeface.label)
                    Spacer()
                    Image(systemName: open ? "chevron.up" : "chevron.down").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
                }
                .frame(minHeight: Metrics.touch)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            if open {
                ForEach(plan.assumptions + plan.notes, id: \.self) { line in
                    Text(line).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }
}
