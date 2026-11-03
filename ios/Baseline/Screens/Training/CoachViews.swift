import Charts
import SwiftUI

enum ScheduleRoute: Hashable {
    case editWeek
}

/// The blue pill used for the main page's primary links (e.g. "Compare training blocks →").
struct BluePill: View {
    let title: String

    var body: some View {
        HStack(spacing: Spacing.xs) {
            Text(title)
            Image(systemName: "arrow.right").font(.system(size: 13, weight: .semibold))
        }
        .font(Typeface.label)
        .foregroundStyle(.white)
        .padding(.horizontal, Spacing.l)
        .frame(height: 40)
        .background(Color.action, in: .capsule)
    }
}

// MARK: - Next session

/// The next session in the athlete's usual week, with advice adjusted to recent training.
struct NextSessionCard: View {
    @Environment(Session.self) private var session
    @State private var state: NextSessionState?
    @State private var failed = false

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            HStack(alignment: .firstTextBaseline) {
                Eyebrow("Next session")
                Spacer()
                NavigationLink(value: ScheduleRoute.editWeek) {
                    HStack(spacing: Spacing.xs) {
                        Image(systemName: "calendar").font(.system(size: 12, weight: .semibold))
                        Text("Edit schedule")
                    }
                    .font(Typeface.caption.weight(.medium))
                    .foregroundStyle(.ink)
                    .padding(.horizontal, Spacing.m)
                    .frame(height: 30)
                    .overlay(Capsule().stroke(Color.chipBorder, lineWidth: 1))
                    .contentShape(.capsule)
                }
                .buttonStyle(.plain)
            }
            content
        }
        .card(padding: Spacing.l)
        .task(id: session.dataVersion) {
            do {
                state = try await session.nextSession()
                failed = false
            } catch {
                failed = true
            }
        }
    }

    @ViewBuilder
    private var content: some View {
        if let state, let next = state.session {
            let row = HStack(alignment: .top, spacing: Spacing.m) {
                if let sport = SportView(rawValue: next.sport) { SportIcon(sport: sport, size: 34) }
                VStack(alignment: .leading, spacing: 3) {
                    Text(next.when).font(Typeface.caption).foregroundStyle(Color.action)
                    Text(next.title + (next.minutes.map { " · \($0) min" } ?? "")).font(Typeface.headline)
                    if let advice = next.advice {
                        Text(advice.capitalizedFirst + ".").font(Typeface.callout).foregroundStyle(.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer(minLength: 0)
                if next.suggestsWorkout == true {
                    Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
                        .padding(.top, Spacing.m)
                }
            }
            if next.suggestsWorkout == true {
                NavigationLink(value: PlanRoute.nextWorkout) { row.contentShape(.rect) }
                    .buttonStyle(.plain)
                    .accessibilityHint("Opens the suggested workout and why")
            } else {
                row.accessibilityElement(children: .combine)
            }
            if let after = state.after, !after.isEmpty {
                Text("Then: " + after.map { "\($0.when) \($0.title.lowercased())" }.joined(separator: ", "))
                    .font(Typeface.caption).foregroundStyle(.inkMuted)
            }
        } else if let state {
            Text(state.message ?? "Nothing scheduled.").font(Typeface.callout).foregroundStyle(.inkMuted)
                .fixedSize(horizontal: false, vertical: true)
        } else if failed {
            Text("Your next session couldn't be loaded.").font(Typeface.callout).foregroundStyle(.inkMuted)
        } else {
            // Text rather than a spinner: the card takes the per-pixel scroll blur,
            // which can't draw UIKit-backed views like ProgressView.
            Text("Finding your next session…").font(Typeface.callout).foregroundStyle(.inkMuted)
        }
    }
}

// MARK: - Overview

/// Two short sentences about one sport: how it's going and what's next.
struct OverviewCard: View {
    @Environment(Session.self) private var session
    let sport: String
    @State private var overview: SportOverview?

    var body: some View {
        Group {
            if let overview {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    HStack(spacing: Spacing.xs) {
                        Image(systemName: "sparkles").font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.action)
                        Text("OVERVIEW").font(Typeface.caption).tracking(1.1).foregroundStyle(.inkMuted)
                    }
                    ForEach(Array(overview.sentences.enumerated()), id: \.offset) { index, sentence in
                        Text(sentence)
                            .font(index == 0 ? Typeface.body : Typeface.callout)
                            .foregroundStyle(index == 0 ? Color.ink : Color.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(Spacing.l)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.action.opacity(0.1), in: .rect(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color.action.opacity(0.35), lineWidth: 1))
                .accessibilityElement(children: .combine)
                .accessibilityHint(overview.basis)
            } else {
                Color.clear.frame(height: 1)
            }
        }
        .task(id: "\(sport)-\(session.dataVersion)") { overview = try? await session.overview(sport: sport) }
    }
}

// MARK: - Cycling power trend

/// Average power ride by ride, against the FTP setting, then the FTP and its projection.
struct PowerTrendSection: View {
    @Environment(Session.self) private var session
    @AppStorage("insights.powerTrend.range") private var range = "3m"
    @State private var trend: PowerTrend?
    @State private var problem: String?
    @State private var selected: Int?

    private struct Key: Hashable { let range: String; let version: Int }

    var body: some View {
        BlurStack(spacing: Spacing.m) {
            if let trend {
                HStack(alignment: .firstTextBaseline) {
                    Text("Average power").font(Typeface.title2).accessibilityAddTraits(.isHeader)
                    Spacer()
                    Menu {
                        ForEach(trend.ranges) { option in
                            Button { range = option.key } label: {
                                if option.key == trend.range { Label(option.label.capitalizedFirst, systemImage: "checkmark") }
                                else { Text(option.label.capitalizedFirst) }
                            }
                        }
                    } label: {
                        HStack(spacing: Spacing.xs) {
                            Text(trend.rangeLabel.capitalizedFirst)
                            Image(systemName: "chevron.down").font(.footnote.weight(.semibold))
                        }
                        .font(Typeface.callout).foregroundStyle(Color.chartLine).frame(minHeight: Metrics.touch)
                    }
                }
                .scrollBlur(.uniform)
                if trend.points.isEmpty {
                    Text("No rides with a power meter in the \(trend.rangeLabel).").foregroundStyle(.inkMuted)
                        .card(padding: Spacing.l)
                } else {
                    DatedLineChart(
                        points: trend.points.compactMap { point in
                            DateText.day(point.date).map {
                                DatedPoint(id: point.activityId, day: $0, value: point.value, display: point.display, label: point.label)
                            }
                        },
                        unit: "W",
                        allowsNegativeFloor: true,
                        selected: $selected
                    )
                    .accessibilityLabel("Average power by ride, watts")
                    if let point = trend.points.first(where: { $0.activityId == selected }) ?? trend.points.last {
                        NavigationLink(value: point.activityId) {
                            HStack {
                                Text("\(point.label) · \(point.name): \(point.display)").font(Typeface.callout)
                                Spacer()
                                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.inkMuted)
                            }
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                    }
                }
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text(trend.ftpText).font(Typeface.headline)
                    Text(trend.projection.text).font(Typeface.callout)
                        .foregroundStyle(trend.projection.available ? Color.ink : Color.inkMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Text(trend.definition).font(Typeface.caption).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 200)
            }
        }
        .task(id: Key(range: range, version: session.dataVersion)) {
            do {
                trend = try await session.powerTrend(range: range)
                problem = nil
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }
}

// MARK: - Weekly schedule editor

/// The athlete's usual week, Monday to Sunday, one row per day. Tap a session to
/// change it, + to add one, then Save.
struct WeeklyScheduleEditor: View {
    @Environment(Session.self) private var session
    @Environment(\.dismiss) private var dismiss
    @State private var days: [WeeklySchedule.Day] = (0..<7).map { WeeklySchedule.Day(weekday: $0, sessions: []) }
    @State private var focuses: [WeeklySchedule.Choice] = []
    @State private var editing: Editing?
    @State private var loaded = false
    @State private var busy = false
    @State private var problem: APIError?
    @State private var changed = false

    private static let names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    struct Editing: Identifiable {
        let weekday: Int
        let index: Int?  // nil: adding
        var id: String { "\(weekday)-\(index.map(String.init) ?? "new")" }
    }

    var body: some View {
        Page {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Your week").font(Typeface.title).accessibilityAddTraits(.isHeader)
                Text("The sessions you usually do. Your next session comes from here, adjusted to how recent training went.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            FormAlert(message: problem?.errorDescription)
            VStack(spacing: 0) {
                ForEach(days) { day in dayRow(day) }
            }
            Button(busy ? "Saving…" : "Save schedule") { Task { await save() } }
                .buttonStyle(.primary)
                .disabled(busy || !changed)
        }
        .navigationTitle("Schedule")
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $editing) { target in
            NavigationStack {
                PlannedSessionEditor(
                    initial: target.index.map { days[target.weekday].sessions[$0] },
                    day: Self.names[target.weekday],
                    focuses: focuses
                ) { result in
                    apply(result, to: target)
                    editing = nil
                }
            }
            .presentationDetents([.medium, .large])
        }
        .task { await load() }
    }

    private func dayRow(_ day: WeeklySchedule.Day) -> some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            Text(String(Self.names[day.weekday].prefix(3)))
                .font(Typeface.label)
                .frame(width: 40, alignment: .leading)
                .padding(.top, Spacing.s + 2)
            VStack(alignment: .leading, spacing: Spacing.xs) {
                if day.sessions.isEmpty {
                    Text("Rest").font(Typeface.callout).foregroundStyle(.inkMuted).padding(.vertical, Spacing.s)
                }
                ForEach(Array(day.sessions.enumerated()), id: \.element.id) { index, planned in
                    Button { editing = Editing(weekday: day.weekday, index: index) } label: {
                        HStack(spacing: Spacing.s) {
                            if let sport = SportView(rawValue: planned.sport) { SportIcon(sport: sport, size: 20) }
                            VStack(alignment: .leading, spacing: 0) {
                                Text(planned.title ?? planned.focus.capitalized).font(Typeface.callout)
                                Text([planned.minutes.map { "\($0) min" }, planned.timeOfDay.isEmpty ? nil : planned.timeOfDay.capitalized]
                                    .compactMap { $0 }.joined(separator: " · "))
                                    .font(Typeface.caption).foregroundStyle(.inkMuted)
                            }
                            Spacer(minLength: 0)
                        }
                        .padding(.horizontal, Spacing.m)
                        .padding(.vertical, Spacing.s)
                        .background(Color.surface, in: .rect(cornerRadius: 8))
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint("Edit or remove")
                }
            }
            Button { editing = Editing(weekday: day.weekday, index: nil) } label: {
                Image(systemName: "plus").font(.system(size: 14, weight: .semibold))
                    .frame(width: 36, height: 36)
                    .background(Color.action.opacity(0.18), in: .circle)
                    .foregroundStyle(Color.action)
            }
            .buttonStyle(.plain)
            .disabled(day.sessions.count >= 4)
            .accessibilityLabel("Add a session on \(Self.names[day.weekday])")
        }
        .padding(.vertical, Spacing.s)
        .overlay(alignment: .bottom) { Rule() }
    }

    private func apply(_ result: PlannedSessionEditor.Result, to target: Editing) {
        switch result {
        case .save(var planned):
            let sport = SportView(rawValue: planned.sport)
            planned.title = planned.sport == "strength" ? "Strength session"
                : "\(focuses.first { $0.key == planned.focus }?.label ?? planned.focus.capitalized) \(sport.map(SessionNoun.of) ?? planned.sport)"
            if let index = target.index { days[target.weekday].sessions[index] = planned }
            else { days[target.weekday].sessions.append(planned) }
        case .delete:
            if let index = target.index { days[target.weekday].sessions.remove(at: index) }
        case .cancel:
            return
        }
        changed = true
    }

    private func load() async {
        guard !loaded else { return }
        do {
            let week = try await session.weeklySchedule()
            days = week.days
            focuses = week.focuses ?? []
            loaded = true
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }

    private func save() async {
        busy = true
        defer { busy = false }
        let input = WeeklyScheduleInput(days: days.map { day in
            WeeklyScheduleInput.Day(weekday: day.weekday, sessions: day.sessions.map {
                WeeklyScheduleInput.Session(sport: $0.sport, focus: $0.focus, minutes: $0.minutes, timeOfDay: $0.timeOfDay)
            })
        })
        do {
            let saved = try await session.saveWeeklySchedule(input)
            days = saved.days
            changed = false
            dismiss()
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }
}

private enum SessionNoun {
    static func of(_ sport: SportView) -> String {
        switch sport {
        case .cycling: "ride"
        case .running: "run"
        case .swimming: "swim"
        default: "session"
        }
    }
}

/// Add or change one planned session: sport, focus, duration, time of day.
private struct PlannedSessionEditor: View {
    enum Result { case save(WeeklySchedule.Planned), delete, cancel }

    let initial: WeeklySchedule.Planned?
    let day: String
    let focuses: [WeeklySchedule.Choice]
    let done: (Result) -> Void

    @State private var sport = "running"
    @State private var focus = "easy"
    @State private var minutes = 45
    @State private var timeOfDay = ""

    private static let sports = [("cycling", "Ride"), ("running", "Run"), ("swimming", "Swim"), ("strength", "Lift")]
    private static let times = [("", "Any"), ("morning", "Morning"), ("midday", "Midday"), ("evening", "Evening")]

    private var focusOptions: [WeeklySchedule.Choice] {
        sport == "strength" ? focuses.filter { $0.key == "strength" } : focuses.filter { $0.key != "strength" }
    }

    var body: some View {
        Page {
            choiceRow("Sport", options: Self.sports, selection: $sport)
                .onChange(of: sport) { _, new in
                    if new == "strength" { focus = "strength" } else if focus == "strength" { focus = "easy" }
                }
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Focus").font(Typeface.label)
                FlowLayout {
                    ForEach(focusOptions, id: \.key) { option in
                        Chip(title: option.label, selected: focus == option.key) { focus = option.key }
                    }
                }
            }
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Duration").font(Typeface.label)
                HStack(spacing: Spacing.m) {
                    stepper("minus", label: "15 minutes shorter") { minutes = max(15, minutes - 15) }
                    Text("\(minutes) min").font(Typeface.title2).monospacedDigit().frame(minWidth: 96)
                    stepper("plus", label: "15 minutes longer") { minutes = min(360, minutes + 15) }
                }
            }
            choiceRow("Time of day", options: Self.times, selection: $timeOfDay)
            Button("Save") {
                done(.save(WeeklySchedule.Planned(sport: sport, focus: focus, minutes: minutes, timeOfDay: timeOfDay)))
            }
            .buttonStyle(.primary)
            if initial != nil {
                Button("Remove from \(day)") { done(.delete) }.buttonStyle(.destructive)
            }
        }
        .navigationTitle(initial == nil ? "Add to \(day)" : "Edit \(day)")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { done(.cancel) } } }
        .onAppear {
            guard let initial else { return }
            sport = initial.sport
            focus = initial.focus
            minutes = initial.minutes ?? 45
            timeOfDay = initial.timeOfDay
        }
    }

    private func choiceRow(_ title: String, options: [(String, String)], selection: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(title).font(Typeface.label)
            FlowLayout {
                ForEach(options, id: \.0) { key, label in
                    Chip(title: label, selected: selection.wrappedValue == key) { selection.wrappedValue = key }
                }
            }
        }
    }

    private func stepper(_ symbol: String, label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.body.weight(.semibold))
                .frame(width: 44, height: 44)
                .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(Color.chipBorder, lineWidth: 1))
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
    }
}
