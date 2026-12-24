import SwiftUI

/// Builds or changes a plan, one question at a time. Answers are saved before the
/// last step, which shows the week the server would build. Nothing changes the
/// plan until "Start this plan". Recorded training is never touched.
struct PlanSetupFlow: View {
    @Environment(Session.self) private var session
    /// A week the coach already built. The flow opens on it, and starting it saves its answers first.
    var prefill: CoachPlanDraft? = nil
    /// Opens on this question with the saved answers, such as the week itself after onboarding.
    var startAt: PlanDraft.Question? = nil
    /// Called once the plan has started, before `close`. Cancelling doesn't call it.
    var onStarted: (() async -> Void)? = nil
    let close: () -> Void

    @State private var state: TrainingSetupState?
    @State private var draft = PlanDraft()
    @State private var step = 0
    @State private var problem: String?
    @State private var busy = false
    @State private var proposal: PlanProposal?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var question: PlanDraft.Question { draft.questions[min(step, draft.questions.count - 1)] }

    var body: some View {
        NavigationStack {
            Group {
                if state != nil {
                    page
                } else if let problem {
                    VStack(alignment: .leading, spacing: Spacing.l) {
                        FormAlert(message: problem)
                        Button("Try again") { Task { await load() } }.buttonStyle(.secondary)
                    }
                    .padding(Spacing.l)
                    .frame(maxHeight: .infinity, alignment: .top)
                } else {
                    ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .pageBackground()
            .toolbar {
                if step > 0 && prefill == nil {
                    ToolbarItem(placement: .topBarLeading) { Button("Back") { move(-1) } }
                }
                ToolbarItem(placement: .topBarTrailing) { Button("Cancel", action: close) }
            }
            .navigationBarTitleDisplayMode(.inline)
        }
        .task { await load() }
    }

    private var page: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: Spacing.xs) {
                ForEach(0..<draft.questions.count, id: \.self) { index in
                    Capsule().fill(index <= step ? Color.ink : Color.rule).frame(height: 3)
                }
            }
            .accessibilityHidden(true)
            .padding(.horizontal, Spacing.l)
            .padding(.top, Spacing.s)

            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.xl) {
                    current
                }
                .padding(Spacing.l)
                .frame(maxWidth: .infinity, alignment: .leading)
                .id(question)
                .transition(reduceMotion ? .opacity : .asymmetric(insertion: .opacity.combined(with: .offset(y: 12)), removal: .opacity))
            }
            .softTopEdge()

            VStack(spacing: Spacing.s) {
                FormAlert(message: problem)
                if question == .review {
                    Button(busy ? "Starting…" : "Start this plan") { Task { await start() } }
                        .buttonStyle(.primary)
                        .disabled(busy || proposal?.status != "ready")
                } else {
                    Button(busy ? "Saving…" : "Continue") { Task { await forward() } }
                        .buttonStyle(.primary)
                        .disabled(busy || !draft.canContinue(from: question))
                }
            }
            .padding(Spacing.l)
        }
    }

    @ViewBuilder
    private var current: some View {
        switch question {
        case .sports: SportsQuestion(draft: $draft, hasSwimming: state?.hasSwimming == true)
        case .goal: GoalQuestion(draft: $draft, options: state?.goalOptions ?? [])
        case .others: OthersQuestion(draft: $draft)
        case .experience: ExperienceQuestion(draft: $draft, recorded: state?.recordedSessionsPerWeek)
        case .time: TimeQuestion(draft: $draft, weekStart: session.account?.profile.weekStart ?? .monday)
        case .equipment: EquipmentQuestion(draft: $draft)
        case .review: ReviewStep(proposal: proposal)
        }
    }

    private func move(_ by: Int) {
        problem = nil
        withAnimation(reduceMotion ? nil : .smooth(duration: 0.28)) { step = max(0, min(draft.questions.count - 1, step + by)) }
    }

    private func load() async {
        problem = nil
        do {
            let loaded = try await session.trainingSetup()
            draft = PlanDraft(from: loaded)
            if let prefill {
                proposal = prefill.proposal
                step = draft.questions.count - 1
            } else if let startAt, let index = draft.questions.firstIndex(of: startAt) {
                if startAt == .review { proposal = try await session.planProposal() }
                step = index
            }
            state = loaded
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    /// The last answer saves the setup, then asks the server what plan it would build.
    private func forward() async {
        let next = draft.questions[min(step + 1, draft.questions.count - 1)]
        guard next == .review, let input = draft.input else {
            move(1)
            return
        }
        busy = true
        problem = nil
        do {
            try await session.saveTrainingSetup(input)
            proposal = try await session.planProposal()
            move(1)
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
        busy = false
    }

    private func start() async {
        busy = true
        problem = nil
        do {
            if let prefill { try await session.saveTrainingSetup(prefill.input) }
            try await session.startPlan()
            await onStarted?()
            close()
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
            busy = false
        }
    }
}

// MARK: - Questions

private struct QuestionTitle: View {
    let text: String
    var detail: String?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(text).font(Typeface.title).accessibilityAddTraits(.isHeader)
            if let detail {
                Text(detail).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// A full-width row that shows whether it's selected.
private struct OptionRow: View {
    let title: String
    var detail: String?
    var sport: SportView?
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Spacing.m) {
                if let sport { SportIcon(sport: sport, size: 30) }
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(Typeface.body)
                    if let detail {
                        Text(detail).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer(minLength: 0)
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 22, weight: .light))
                    .foregroundStyle(selected ? Color.info : Color.inkFaint)
                    .accessibilityHidden(true)
            }
            .padding(Spacing.m)
            .frame(minHeight: 60)
            .background(selected ? Color.surfaceRaised : Color.surface, in: .rect(cornerRadius: Metrics.cardRadius))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
    }
}

private struct SportsQuestion: View {
    @Binding var draft: PlanDraft
    let hasSwimming: Bool

    var body: some View {
        QuestionTitle(text: "What are you training?")
        VStack(spacing: Spacing.s) {
            ForEach(PlanDraft.order, id: \.self) { sport in
                if let view = SportView(rawValue: sport) {
                    OptionRow(title: view.label, sport: view, selected: draft.sports.contains(sport)) { draft.toggle(sport: sport) }
                }
            }
        }
        if hasSwimming {
            Text("Swims stay in Progress. They aren’t planned yet.").font(Typeface.callout).foregroundStyle(.inkMuted)
        }
    }
}

private struct GoalQuestion: View {
    @Binding var draft: PlanDraft
    let options: [TrainingSetupState.GoalOption]

    var body: some View {
        QuestionTitle(text: "What matters most?")
        VStack(spacing: Spacing.s) {
            ForEach(options.filter { draft.sports.contains($0.sport) }) { option in
                OptionRow(title: option.label, sport: SportView(rawValue: option.sport), selected: draft.mainGoal == option) {
                    draft.choose(goal: option)
                }
            }
        }
    }
}

private struct OthersQuestion: View {
    @Binding var draft: PlanDraft

    var body: some View {
        if draft.otherSports.count == 1, let only = draft.otherSports.first, let view = SportView(rawValue: only) {
            QuestionTitle(text: "And \(view.label.lowercased())?")
        } else {
            QuestionTitle(text: "And the rest?", detail: "One can be a second goal.")
        }
        VStack(alignment: .leading, spacing: Spacing.xl) {
            ForEach(draft.otherSports, id: \.self) { sport in
                if let view = SportView(rawValue: sport) {
                    VStack(alignment: .leading, spacing: Spacing.m) {
                        if draft.otherSports.count > 1 {
                            HStack(spacing: Spacing.m) {
                                SportIcon(sport: view, size: 26)
                                Text(view.label).font(Typeface.headline)
                            }
                        }
                        FlowLayout {
                            Chip(title: "Maintain", selected: draft.improving != sport) { if draft.improving == sport { draft.improving = nil } }
                            Chip(title: "Improve", selected: draft.improving == sport) { draft.improving = sport }
                        }
                    }
                }
            }
        }
    }
}

private struct ExperienceQuestion: View {
    @Binding var draft: PlanDraft
    let recorded: Int?

    private static let levels = [
        ("new", "Just starting", "New, or back after a long break"),
        ("some", "I train regularly", "Most weeks, without a formal plan"),
        ("experienced", "Years of structured training", "Comfortable with hard sessions"),
    ]

    var body: some View {
        QuestionTitle(text: "Where are you starting from?")
        VStack(spacing: Spacing.s) {
            ForEach(Self.levels, id: \.0) { key, title, detail in
                OptionRow(title: title, detail: detail, selected: draft.experience == key) { draft.experience = key }
            }
        }
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text("Sessions in a usual week lately").font(Typeface.label)
            HStack(spacing: Spacing.m) {
                Stepper(value: Binding(get: { draft.recent ?? recorded ?? 2 }, set: { draft.recent = $0 }), in: 0...14) {
                    Text(draft.recent.map(String.init) ?? "Not sure").font(Typeface.title2).monospacedDigit()
                }
                .accessibilityLabel("Sessions in a usual week")
            }
            if draft.recent != nil {
                Button("I’m not sure") { draft.recent = nil }.buttonStyle(.plain).font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            if let recorded {
                Text("You recorded about \(recorded) a week over the last 4 weeks.").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
        }
    }
}

private struct TimeQuestion: View {
    @Binding var draft: PlanDraft
    let weekStart: WeekStart

    private static let names = ["M", "T", "W", "T", "F", "S", "S"]
    private static let full = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    private var order: [Int] { weekStart == .sunday ? [6, 0, 1, 2, 3, 4, 5] : Array(0...6) }

    var body: some View {
        QuestionTitle(text: "When can you train?")
        HStack(spacing: Spacing.xs) {
            ForEach(order, id: \.self) { day in
                let on = draft.days.contains(day)
                Button {
                    if on { draft.days.remove(day) } else { draft.days.insert(day) }
                } label: {
                    Text(Self.names[day]).font(Typeface.headline)
                        .foregroundStyle(on ? Color.onCream : Color.ink)
                        .frame(maxWidth: .infinity, minHeight: Metrics.touch)
                        .background(on ? Color.cream : Color.surface, in: .rect(cornerRadius: Metrics.cardRadius))
                        .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Self.full[day])
                .accessibilityAddTraits(on ? [.isSelected, .isButton] : .isButton)
            }
        }
        FlowLayout {
            ForEach([("", "Any time"), ("morning", "Morning"), ("midday", "Midday"), ("evening", "Evening")], id: \.0) { key, label in
                Chip(title: label, selected: draft.timeOfDay == key) { draft.timeOfDay = key }
            }
        }
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text("Time each week, at most").font(Typeface.label)
            Stepper(value: $draft.weeklyMinutes, in: 30...900, step: 30) {
                Text(hours(draft.weeklyMinutes)).font(Typeface.figure).monospacedDigit().contentTransition(.numericText())
            }
            .accessibilityLabel("Time each week")
            .accessibilityValue(hours(draft.weeklyMinutes))
        }
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text("Longest session").font(Typeface.label)
            FlowLayout {
                ForEach([(45, "45 min"), (60, "1 h"), (90, "1 h 30"), (120, "2 h"), (nil, "No limit")] as [(Int?, String)], id: \.1) { minutes, label in
                    Chip(title: label, selected: draft.longest == minutes) { draft.longest = minutes }
                }
            }
        }
    }

    private func hours(_ minutes: Int) -> String {
        minutes % 60 == 0 ? "\(minutes / 60) h" : (minutes < 60 ? "\(minutes) min" : "\(minutes / 60) h \(minutes % 60)")
    }
}

private struct EquipmentQuestion: View {
    @Binding var draft: PlanDraft

    var body: some View {
        QuestionTitle(text: "Where do you lift?")
        VStack(spacing: Spacing.s) {
            OptionRow(title: "Full gym", detail: "Barbell, bench, and rack", selected: draft.equipment == "full_gym") { draft.equipment = "full_gym" }
            OptionRow(title: "Dumbbells", detail: "At home or a small gym", selected: draft.equipment == "dumbbells") { draft.equipment = "dumbbells" }
            OptionRow(title: "Body weight", detail: "A pull-up bar is enough", selected: draft.equipment == "bodyweight") { draft.equipment = "bodyweight" }
        }
    }
}

private struct ReviewStep: View {
    let proposal: PlanProposal?

    var body: some View {
        if let proposal {
            if proposal.status == "ready" {
                QuestionTitle(text: "Your week", detail: summary(proposal))
                VStack(alignment: .leading, spacing: 0) {
                    Rule()
                    ForEach(proposal.days) { day in
                        VStack(alignment: .leading, spacing: Spacing.s) {
                            HStack(alignment: .firstTextBaseline) {
                                Text(day.name).font(Typeface.callout).foregroundStyle(.inkMuted)
                                Spacer()
                                Text(day.session.duration).font(Typeface.callout).foregroundStyle(.inkMuted).monospacedDigit()
                            }
                            Text(day.session.title).font(Typeface.headline)
                            if day.session.segments.isEmpty {
                                Text(day.session.exercises.map(\.name).joined(separator: ", "))
                                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                            } else {
                                WorkoutShape(segments: day.session.segments, height: 34, isInteractive: false)
                            }
                        }
                        .padding(.vertical, Spacing.m)
                        Rule()
                    }
                }
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Eyebrow("Assumptions")
                    ForEach(proposal.assumptions + proposal.notes, id: \.self) { line in
                        Text(line).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                    }
                }
            } else {
                QuestionTitle(text: "That doesn’t fit yet", detail: proposal.message)
            }
        }
    }

    private func summary(_ proposal: PlanProposal) -> String {
        guard let planned = proposal.plannedLabel, let budget = proposal.budgetLabel, let weeks = proposal.weeks else { return "" }
        return "\(planned) of your \(budget). \(weeks) weeks, the last one lighter."
    }
}
