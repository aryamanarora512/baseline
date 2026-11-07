import SwiftUI

struct PlanSessionRoute: Hashable {
    let session: PlanSession
}

/// Where every main tab can go from a session or an activity.
extension View {
    func trainingDestinations() -> some View {
        self
            .navigationDestination(for: PlanSessionRoute.self) { PlanSessionDetail(session: $0.session) }
            .navigationDestination(for: Int.self) { ActivityDetailView(activityID: $0) }
            .navigationDestination(for: ExerciseRoute.self) { ExerciseProgressView(key: $0.key) }
            .navigationDestination(for: ScheduleRoute.self) { _ in WeeklyScheduleEditor() }
            .navigationDestination(for: PlanRoute.self) { route in
                switch route {
                case .nextWorkout: NextWorkoutView()
                case .trainingZones: TrainingZonesView()
                }
            }
    }
}

/// Today's workout, or a session in the plan: what it is, its shape, and the one thing to aim for.
struct PlanSessionSummary: View {
    let session: PlanSession
    var shapeHeight: CGFloat = 64
    /// The one-line aim under the shape. The full session lists every block instead.
    var showsHeadline = true
    @State private var selectedBlock: Int?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            HStack(alignment: .center, spacing: Spacing.m) {
                if let sport = SportView(rawValue: session.sport) { SportIcon(sport: sport, size: 32) }
                VStack(alignment: .leading, spacing: 1) {
                    Text(session.title).font(Typeface.title2).accessibilityAddTraits(.isHeader)
                    Text(session.duration).font(Typeface.callout).foregroundStyle(.inkMuted)
                }
                Spacer(minLength: 0)
            }
            if !session.segments.isEmpty {
                WorkoutShape(segments: session.segments, height: shapeHeight, selected: $selectedBlock)
                WorkoutLegend(segments: session.segments, selected: selectedBlock)
                if showsHeadline, let headline = session.headline {
                    Text(headline).font(Typeface.callout).foregroundStyle(.inkMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if !session.exercises.isEmpty {
                LiftList(exercises: session.exercises)
                if let cue = session.cue {
                    Text(cue).font(Typeface.callout).foregroundStyle(.inkMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }
}

/// Marking a session done records only what the athlete said. It never creates an activity.
struct PlanSessionActions: View {
    @Environment(Session.self) private var session
    let planned: PlanSession
    /// Whether "Skip" is offered beside the main action. Today keeps to one action.
    var offersSkip = false
    var onChange: (PlanSession) -> Void = { _ in }

    @State private var busy = false
    @State private var problem: String?
    @State private var logging = false

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            FormAlert(message: problem)
            if planned.isOpen {
                if planned.sport == "strength" {
                    Button("Log sets") { logging = true }.buttonStyle(.primary)
                } else {
                    Button(busy ? "Saving…" : "Mark done") { set("completed") }.buttonStyle(.primary).disabled(busy)
                }
                if offersSkip {
                    Button("Skip this session") { set("skipped") }.buttonStyle(.quiet).disabled(busy)
                }
            } else if let activity = planned.activityId {
                NavigationLink(value: activity) { closed("Done. See what you recorded.", symbol: "checkmark.circle.fill") }
                    .buttonStyle(.plain)
            } else if planned.state == "completed" || planned.state == "skipped" {
                HStack {
                    closed(planned.state == "completed" ? "Done" : "Skipped",
                           symbol: planned.state == "completed" ? "checkmark.circle.fill" : "minus.circle")
                    Spacer()
                    Button("Undo") { set("planned") }.buttonStyle(.plain)
                        .font(Typeface.label).disabled(busy)
                }
            }
        }
        .sheet(isPresented: $logging) {
            NavigationStack { StrengthLogFlow(done: { logging = false }) }
        }
    }

    private func closed(_ text: String, symbol: String) -> some View {
        HStack(spacing: Spacing.s) {
            Image(systemName: symbol).foregroundStyle(.info).accessibilityHidden(true)
            Text(text).font(Typeface.label)
        }
        .frame(minHeight: Metrics.touch)
    }

    private func set(_ status: String) {
        guard let id = planned.id else { return }
        Task {
            busy = true
            problem = nil
            do {
                onChange(try await session.setPlanSession(id: id, status: status))
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
            busy = false
        }
    }
}

/// One session in full: why it's there, each block, and what to do with it.
struct PlanSessionDetail: View {
    @State var session: PlanSession

    var body: some View {
        Page {
            PlanSessionSummary(session: session, shapeHeight: 96, showsHeadline: false)
            Text(session.purpose).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            if session.recoveryWeek == true {
                Text("Lighter week. Shorter sessions, nothing hard.").font(Typeface.callout).foregroundStyle(.info)
            }
            if let note = session.changeNote {
                Text(note).font(Typeface.callout).foregroundStyle(.ice)
            }
            if !session.segments.isEmpty { blocks }
            if let target = session.exercises.compactMap(\.basedOn).first {
                Text("Targets build on your last sets, such as \(target).").font(Typeface.callout).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if session.id != nil {
                PlanSessionActions(planned: session, offersSkip: true) { session = $0 }
            }
        }
        .navigationTitle(session.dayLabel ?? "")
        .navigationBarTitleDisplayMode(.inline)
    }

    /// Repeats collapse into one line each, so a run of intervals stays readable.
    private var blocks: some View {
        VStack(alignment: .leading, spacing: 0) {
            Rule()
            ForEach(Array(PlanSegment.grouped(session.segments).enumerated()), id: \.offset) { _, block in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(block.count > 1 ? "\(block.count) × \(block.segment.label)" : block.segment.label).font(Typeface.body)
                        Text(block.segment.target ?? block.segment.cue).font(Typeface.callout).foregroundStyle(.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: Spacing.s)
                    Text("\(block.segment.minutes) min").font(Typeface.callout).foregroundStyle(.inkMuted).monospacedDigit()
                }
                .padding(.vertical, Spacing.m)
                .accessibilityElement(children: .combine)
                Rule()
            }
        }
    }
}

/// A compact row for a session further ahead.
struct PlanSessionRow: View {
    let session: PlanSession
    /// The day shown at the leading edge.
    let label: String

    var body: some View {
        HStack(spacing: Spacing.m) {
            RoundedRectangle(cornerRadius: 2).fill(SportColor.of(session.sport)).frame(width: 4, height: 36)
                .opacity(session.state == "missed" || session.state == "skipped" ? 0.35 : 1)
            VStack(alignment: .leading, spacing: 1) {
                Text(session.title).font(Typeface.body)
                Text("\(label) · \(session.duration)").font(Typeface.callout).foregroundStyle(.inkMuted)
                if let note = session.changeNote {
                    Text(note).font(Typeface.caption).foregroundStyle(.ice)
                }
            }
            Spacer(minLength: 0)
            stateLabel
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkFaint)
        }
        .padding(.vertical, Spacing.s)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private var stateLabel: some View {
        switch session.state {
        case "completed":
            Image(systemName: "checkmark.circle.fill").foregroundStyle(.info).accessibilityLabel("Done")
        case "skipped":
            Text("Skipped").font(Typeface.caption).foregroundStyle(.inkMuted)
        case "missed":
            Text("Missed").font(Typeface.caption).foregroundStyle(.inkMuted)
        default:
            EmptyView()
        }
    }
}
