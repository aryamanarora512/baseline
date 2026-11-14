import SwiftUI

struct PlanSessionRoute: Hashable {
    let session: PlanSession
    /// Where a zoom into the session starts from, when it opens from a shape on Today.
    var zoomID: String?
}

/// Where every main tab can go from a session or an activity.
extension View {
    func trainingDestinations(zoom: Namespace.ID? = nil) -> some View {
        self
            .navigationDestination(for: PlanSessionRoute.self) { route in
                if let zoom, let id = route.zoomID {
                    PlanSessionDetail(session: route.session).zoomDestination(id: id, in: zoom)
                } else {
                    PlanSessionDetail(session: route.session)
                }
            }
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
                WorkoutLegend(segments: session.segments)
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
        .closesWorkoutCallouts(isOpen: selectedBlock != nil) { selectedBlock = nil }
    }
}

/// Marking a session done records only what the athlete said. It never creates an activity.
/// "Mark done" answers the tap: it closes into a circle while saving, then draws a tick.
struct PlanSessionActions: View {
    @Environment(Session.self) private var session
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let planned: PlanSession
    /// Whether "Skip" is offered beside the main action. Today keeps to one action.
    var offersSkip = false
    /// A small pill that fits beside a title, for Today.
    var isCompact = false
    var onChange: (PlanSession) -> Void = { _ in }

    @State private var busy = false
    @State private var marking = DonePhase.idle
    @State private var problem: String?
    @State private var logging = false

    /// Open, or still showing the tick after being marked done.
    private var showsMarkDone: Bool { planned.isOpen || marking != .idle }

    var body: some View {
        Group {
            if isCompact { compact } else { full }
        }
        .sheet(isPresented: $logging) {
            NavigationStack { StrengthLogFlow(done: { logging = false }) }
        }
        .sensoryFeedback(.success, trigger: marking) { _, new in new == .done }
    }

    private var full: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            FormAlert(message: problem)
            if showsMarkDone {
                if planned.sport == "strength" {
                    Button("Log sets") { logging = true }.buttonStyle(.primary)
                } else {
                    DoneButton(title: "Mark done", phase: marking, isFullWidth: true) { markDone() }
                }
                if offersSkip && marking == .idle {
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
    }

    @ViewBuilder
    private var compact: some View {
        Group {
            if showsMarkDone {
                if planned.sport == "strength" {
                    Button("Log sets") { logging = true }
                        .font(Typeface.label)
                        .foregroundStyle(Color.onCream)
                        .padding(.horizontal, Spacing.l)
                        .frame(height: DoneButton.compactHeight)
                        .background(Color.cream, in: .capsule)
                        .buttonStyle(.plain)
                } else {
                    DoneButton(title: "Mark done", phase: marking) { markDone() }
                }
            } else if let activity = planned.activityId {
                NavigationLink(value: activity) {
                    Text("See it").font(Typeface.label).frame(minHeight: DoneButton.compactHeight).contentShape(.rect)
                }
                .buttonStyle(.plain)
            } else if planned.state == "completed" {
                // The tick stays where the button was. Tapping it offers the way back.
                Menu {
                    Button("Mark as not done", systemImage: "arrow.uturn.backward") { set("planned") }
                } label: {
                    DoneButton.tick(animated: false)
                }
                .disabled(busy)
                .accessibilityLabel("Done")
                .accessibilityHint("Offers to mark it as not done")
            } else {
                Button("Undo") { set("planned") }.buttonStyle(.plain).font(Typeface.label)
                    .frame(minHeight: DoneButton.compactHeight).disabled(busy)
            }
        }
        .fixedSize()
        .alert("That didn't save", isPresented: Binding(get: { problem != nil && isCompact }, set: { if !$0 { problem = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(problem ?? "")
        }
    }

    private func closed(_ text: String, symbol: String) -> some View {
        HStack(spacing: Spacing.s) {
            Image(systemName: symbol).foregroundStyle(.info).accessibilityHidden(true)
            Text(text).font(Typeface.label)
        }
        .frame(minHeight: Metrics.touch)
    }

    /// Saves, draws the tick, and only then lets the screen move on, so the tick is seen.
    private func markDone() {
        guard let id = planned.id, marking == .idle else { return }
        problem = nil
        withAnimation(reduceMotion ? nil : Motion.standard) { marking = .working }
        Task {
            do {
                let updated = try await session.setPlanSession(id: id, status: "completed", announce: false)
                withAnimation(reduceMotion ? nil : Motion.standard) { marking = .done }
                try? await Task.sleep(for: .milliseconds(reduceMotion ? 350 : 950))
                onChange(updated)
                session.trainingDataChanged()
                marking = .idle
            } catch {
                withAnimation(reduceMotion ? nil : Motion.standard) { marking = .idle }
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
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

enum DonePhase: Equatable { case idle, working, done }

/// A cream button that becomes a circle while it saves, then a tick once it has. Full width
/// on a session's own page, a small pill beside a title on Today.
struct DoneButton: View {
    static let compactHeight: CGFloat = 38

    let title: String
    let phase: DonePhase
    var isFullWidth = false
    let action: () -> Void

    private var height: CGFloat { isFullWidth ? Metrics.touch : Self.compactHeight }

    var body: some View {
        Button(action: action) {
            ZStack {
                switch phase {
                case .idle:
                    Text(title).font(isFullWidth ? Typeface.body : Typeface.label).lineLimit(1).fixedSize()
                        .transition(.opacity)
                case .working:
                    ProgressView().controlSize(.small).tint(Color.onCream).transition(.opacity)
                case .done:
                    DoneTick(size: height * 0.42).transition(.opacity)
                }
            }
            .foregroundStyle(Color.onCream)
            .padding(.horizontal, phase == .idle ? (isFullWidth ? Spacing.xl : Spacing.l) : 0)
            .frame(width: phase == .idle ? nil : height, height: height)
            .frame(maxWidth: phase == .idle && isFullWidth ? .infinity : nil)
            .background(Color.cream, in: RoundedRectangle(cornerRadius: phase == .idle && isFullWidth ? Metrics.radius : height / 2))
            .contentShape(.rect)
        }
        .buttonStyle(PressFade())
        .disabled(phase != .idle)
        .frame(maxWidth: isFullWidth ? .infinity : nil)
        .accessibilityLabel(phase == .done ? "Done" : phase == .working ? "Saving" : title)
    }

    /// The finished state on its own: a cream circle with a tick.
    static func tick(animated: Bool) -> some View {
        DoneTick(size: compactHeight * 0.42, animated: animated)
            .frame(width: compactHeight, height: compactHeight)
            .background(Color.cream, in: .circle)
    }
}

private struct PressFade: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// A tick that draws itself from the short stroke to the long one.
struct DoneTick: View {
    var size: CGFloat
    var animated = true
    @State private var drawn = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        TickShape()
            .trim(from: 0, to: drawn || !animated ? 1 : 0)
            .stroke(Color.onCream, style: StrokeStyle(lineWidth: max(2, size * 0.15), lineCap: .round, lineJoin: .round))
            .frame(width: size, height: size)
            .onAppear {
                guard animated, !drawn else { return }
                if reduceMotion { drawn = true } else {
                    withAnimation(.easeOut(duration: 0.3).delay(0.08)) { drawn = true }
                }
            }
            .accessibilityHidden(true)
    }
}

private struct TickShape: Shape {
    func path(in rect: CGRect) -> Path {
        var path = Path()
        path.move(to: CGPoint(x: rect.minX + rect.width * 0.1, y: rect.minY + rect.height * 0.54))
        path.addLine(to: CGPoint(x: rect.minX + rect.width * 0.38, y: rect.minY + rect.height * 0.8))
        path.addLine(to: CGPoint(x: rect.minX + rect.width * 0.92, y: rect.minY + rect.height * 0.22))
        return path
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
            Circle().fill(SportColor.of(session.sport)).frame(width: 8, height: 8)
                .opacity(session.state == "missed" || session.state == "skipped" ? 0.35 : 1)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 1) {
                Text(session.title).font(Typeface.body)
                Text("\(label), \(session.duration)").font(Typeface.callout).foregroundStyle(.inkMuted)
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
