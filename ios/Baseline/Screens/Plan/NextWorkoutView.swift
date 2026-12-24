import SwiftUI

/// The expanded next-workout page: the session, why it was chosen, what it was
/// based on, what Baseline doesn't know, alternatives, and scheduling.
struct NextWorkoutView: View {
    @Environment(Session.self) private var session
    @State private var state: NextWorkoutState?
    @State private var problem: String?
    /// The workout on screen: the recommendation, or an alternative being previewed.
    @State private var shown: Workout?
    @State private var previewFtp: Int?
    @State private var scheduling = false
    @State private var dismissed = false
    @State private var notice: String?

    var body: some View {
        Page {
            if let state, let recommendation = state.recommendation, let workout = shown ?? Optional(recommendation.workout) {
                header(recommendation, workout)
                if workout.isRest {
                    Text(workout.purpose).fixedSize(horizontal: false, vertical: true)
                } else {
                    profile(workout, savedFtp: state.ftp?.watts)
                }
                FormAlert(message: notice, tone: .info)
                actions(recommendation, workout, scheduled: state.scheduled.first { $0.workout?.key == workout.key })
                WhyCard(recommendation: recommendation, showingAlternative: workout.key != recommendation.workout.key ? workout : nil)
                alternatives(recommendation, current: workout)
                if let outline = workout.outline, !outline.isEmpty {
                    VStack(alignment: .leading, spacing: Spacing.s) {
                        Eyebrow("The session")
                        ForEach(outline, id: \.self) { Text($0).font(Typeface.callout).monospacedDigit() }
                    }
                }
                ScheduleList(items: state.scheduled)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 200)
            }
        }
        .navigationTitle("Next workout")
        .navigationBarTitleDisplayMode(.inline)
        .task(id: session.dataVersion) { await load() }
        .sheet(isPresented: $scheduling) {
            if let recommendation = state?.recommendation, let workout = shown ?? state?.recommendation?.workout, let today = state?.today {
                ScheduleSheet(workout: workout, recommendationID: recommendation.id, today: today) { message in
                    scheduling = false
                    notice = message
                }
                .presentationDetents([.medium])
                .environment(session)  // as in MainTabs: on a Mac a sheet with no NavigationStack opens without it
            }
        }
    }

    private func load() async {
        do {
            let loaded = try await session.nextWorkout()
            state = loaded
            if shown == nil || !(loaded.recommendation.map { [$0.workout] + $0.alternatives } ?? []).contains(where: { $0.key == shown?.key }) {
                shown = loaded.recommendation?.workout
            }
            if previewFtp == nil { previewFtp = loaded.ftp?.watts }
            problem = nil
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    private func header(_ recommendation: Recommendation, _ workout: Workout) -> some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Text(workout.key == recommendation.workout.key ? "Suggested for today" : "Alternative")
                .font(Typeface.label).foregroundStyle(.inkMuted)
            HStack(alignment: .firstTextBaseline) {
                Text(workout.name).font(Typeface.title).accessibilityAddTraits(.isHeader)
                Spacer()
                if let duration = workout.duration, !workout.isRest {
                    Label(duration, systemImage: "stopwatch").font(Typeface.body).monospacedDigit()
                }
            }
            Text("Chosen by Baseline's planning rules").font(Typeface.callout).foregroundStyle(.inkMuted)
            Text(workout.summary).fixedSize(horizontal: false, vertical: true).padding(.top, Spacing.xs)
        }
    }

    @ViewBuilder
    private func profile(_ workout: Workout, savedFtp: Int?) -> some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            if let steps = workout.steps {
                WorkoutProfileChart(steps: steps).frame(height: 190)
                ZoneLegend(zones: Array(Set(steps.map(\.zone))).sorted())
            }
            HStack(alignment: .center, spacing: Spacing.m) {
                FtpStepper(value: $previewFtp)
                Spacer()
                VStack(alignment: .trailing, spacing: 2) {
                    if let intensity = workout.plannedIntensity { Text("Intensity \(intensity, specifier: "%.2f")") }
                    if let load = workout.plannedLoad { Text("Load \(load)") }
                }
                .font(Typeface.callout)
                .monospacedDigit()
                .accessibilityElement(children: .combine)
            }
            if let previewFtp, previewFtp != savedFtp {
                Button("Save \(previewFtp) W as my FTP from today") { Task { await saveFtp(previewFtp) } }
                    .buttonStyle(.quiet)
            }
            Text(workout.purpose).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        }
        .task(id: previewFtp) { await refreshWatts(for: workout.key) }
    }

    private func refreshWatts(for key: String) async {
        guard let previewFtp, key != "rest", previewFtp != shown?.ftp else { return }
        try? await Task.sleep(for: .milliseconds(250))
        if Task.isCancelled { return }
        if let updated = try? await session.workout(key: key, ftp: previewFtp), updated.key == shown?.key {
            shown = Workout(key: updated.key, name: updated.name, category: updated.category, summary: updated.summary,
                            purpose: updated.purpose, seconds: updated.seconds, duration: updated.duration,
                            plannedIntensity: updated.plannedIntensity, plannedLoad: updated.plannedLoad, ftp: updated.ftp,
                            steps: updated.steps, outline: updated.outline, why: shown?.why)
        }
    }

    private func saveFtp(_ watts: Int) async {
        do {
            _ = try await session.saveFtp(FtpInput(watts: watts, effectiveDate: nil, source: "entered"))
            notice = "Saved. Your FTP is now \(watts) W from today."
        } catch {
            notice = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    @ViewBuilder
    private func actions(_ recommendation: Recommendation, _ workout: Workout, scheduled: ScheduledWorkout?) -> some View {
        if !workout.isRest {
            VStack(spacing: Spacing.m) {
                if let scheduled {
                    Text("Scheduled for \(scheduled.when.lowercased()).").font(Typeface.callout)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Button("Add to another day") { scheduling = true }.buttonStyle(.secondary)
                } else {
                    Button("Add to schedule") { scheduling = true }.buttonStyle(.primary)
                }
                if !dismissed && recommendation.response != "dismissed" && workout.key == recommendation.workout.key {
                    Button("Not this one") {
                        Task {
                            try? await session.dismiss(recommendationID: recommendation.id)
                            dismissed = true
                            notice = "Noted. Pick an alternative below, or skip today."
                        }
                    }
                    .buttonStyle(.quiet)
                }
            }
        }
    }

    private func alternatives(_ recommendation: Recommendation, current: Workout) -> some View {
        let options = ([recommendation.workout] + recommendation.alternatives).filter { $0.key != current.key }
        return VStack(alignment: .leading, spacing: Spacing.m) {
            Eyebrow("Other options")
            ForEach(options) { option in
                Button {
                    shown = option
                    notice = nil
                } label: {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(option.name).font(Typeface.headline)
                            Spacer()
                            if let duration = option.duration, !option.isRest { Text(duration).monospacedDigit() }
                        }
                        Text(option.key == recommendation.workout.key ? "The suggestion." : (option.why ?? option.summary))
                            .font(Typeface.callout).foregroundStyle(.inkMuted).multilineTextAlignment(.leading)
                        if let steps = option.steps { WorkoutProfileChart(steps: steps, compact: true).frame(height: 34) }
                    }
                    .card(padding: Spacing.l)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityHint("Shows this workout instead")
            }
        }
    }
}

/// Why this workout: the rule's explanation, the evidence, and the limits.
private struct WhyCard: View {
    let recommendation: Recommendation
    let showingAlternative: Workout?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Eyebrow("Why this workout")
            if let alternative = showingAlternative {
                Text("You're looking at an alternative to \(recommendation.workout.name). \(alternative.why ?? "")")
                    .font(Typeface.callout).fixedSize(horizontal: false, vertical: true)
            }
            Text(recommendation.headline).fixedSize(horizontal: false, vertical: true)
            ForEach(recommendation.reasons, id: \.self) { reason in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    Text("•")
                    Text(reason).fixedSize(horizontal: false, vertical: true)
                }
                .font(Typeface.callout)
            }

            if !recommendation.evidence.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    Text("Based on these rides").font(Typeface.label).padding(.bottom, Spacing.s)
                    Rule()
                    ForEach(recommendation.evidence) { ride in
                        NavigationLink(value: ride.activityId) {
                            HStack(alignment: .top) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(ride.name).font(Typeface.callout)
                                    Text("\(ride.date) · \(ride.duration ?? "")").font(Typeface.caption).foregroundStyle(.inkMuted)
                                }
                                Spacer()
                                VStack(alignment: .trailing, spacing: 2) {
                                    Text(ride.categoryLabel).font(Typeface.callout)
                                    Text(ride.intensity.map { "Intensity \($0)" } ?? "from \(ride.basis)")
                                        .font(Typeface.caption).foregroundStyle(.inkMuted)
                                }
                            }
                            .padding(.vertical, Spacing.s)
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                        .overlay(alignment: .bottom) { Rule() }
                        .accessibilityElement(children: .combine)
                    }
                }
            }

            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text("Data support: \(recommendation.support.level)").font(Typeface.label)
                Text(recommendation.support.detail).font(Typeface.callout).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text("What Baseline doesn't know").font(Typeface.label)
                ForEach(recommendation.limits, id: \.self) { limit in
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                        Text("•")
                        Text(limit).fixedSize(horizontal: false, vertical: true)
                    }
                    .font(Typeface.callout)
                    .foregroundStyle(.inkMuted)
                }
            }

            Text("Rule: \(recommendation.rule.name) (\(recommendation.rule.id), \(recommendation.rule.version))")
                .font(Typeface.caption).foregroundStyle(.inkMuted)
        }
        .card()
    }
}

/// − 285 + : previews the workout's watts at a different FTP.
struct FtpStepper: View {
    @Binding var value: Int?

    var body: some View {
        HStack(spacing: Spacing.s) {
            Text("FTP").font(Typeface.label).fixedSize()
            stepButton("minus", -5, "Lower FTP by 5 watts")
            Text(value.map { "\($0)" } ?? "—")
                .font(Typeface.title2)
                .monospacedDigit()
                .frame(minWidth: 64, minHeight: 40)
                .background(Color.white.opacity(0.12), in: .rect(cornerRadius: Metrics.radius))
                .accessibilityLabel("FTP \(value ?? 0) watts")
            stepButton("plus", 5, "Raise FTP by 5 watts")
        }
        .fixedSize()
    }

    private func stepButton(_ symbol: String, _ delta: Int, _ label: String) -> some View {
        Button {
            guard let current = value else { return }
            value = min(600, max(50, current + delta))
        } label: {
            Image(systemName: symbol)
                .font(.body.weight(.semibold))
                .frame(width: 40, height: 40)
                .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(Color.chipBorder, lineWidth: 1))
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
    }
}

/// Pick a day for the workout: today, tomorrow, or another date.
private struct ScheduleSheet: View {
    @Environment(Session.self) private var session
    let workout: Workout
    let recommendationID: Int
    let today: String
    let done: (String?) -> Void

    @State private var choice = 0
    @State private var other = Date()
    @State private var problem: String?
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Page {
                Text("Add \(workout.name) to your schedule").font(Typeface.title2)
                ChoiceGroup(label: "Day", selection: $choice, options: [(0, "Today"), (1, "Tomorrow"), (2, "Other day")])
                if choice == 2 {
                    DatePicker("Date", selection: $other, in: Date()..., displayedComponents: .date)
                        .font(Typeface.label)
                }
                FormAlert(message: problem)
                Button(busy ? "Adding…" : "Add to schedule") { Task { await add() } }
                    .buttonStyle(.primary)
                    .disabled(busy)
            }
            .navigationTitle("Schedule")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { done(nil) } } }
        }
    }

    private func add() async {
        busy = true
        defer { busy = false }
        let date: String
        switch choice {
        case 0: date = today
        case 1: date = DateText.adding(days: 1, to: today)
        default: date = DateText.string(from: other)
        }
        do {
            let planned = try await session.schedule(PlanInput(workoutKey: workout.key, date: date, recommendationId: recommendationID))
            done("Added \(workout.name) to your schedule for \(planned.when.lowercased()).")
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }
}

/// Upcoming scheduled workouts, removable.
private struct ScheduleList: View {
    @Environment(Session.self) private var session
    let items: [ScheduledWorkout]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Eyebrow("Your schedule").padding(.bottom, Spacing.s)
            Rule()
            if items.isEmpty {
                Text("Nothing scheduled yet.").font(Typeface.callout).foregroundStyle(.inkMuted).padding(.vertical, Spacing.m)
            }
            ForEach(items) { item in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.workout?.name ?? "Workout")
                        Text("\(item.when)\(item.workout?.duration.map { " · \($0)" } ?? "")")
                            .font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                    Spacer()
                    Button { Task { try? await session.unschedule(id: item.id) } } label: {
                        Image(systemName: "xmark").frame(width: 36, height: 36)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Remove \(item.workout?.name ?? "workout") on \(item.when)")
                }
                .padding(.vertical, Spacing.s)
                .overlay(alignment: .bottom) { Rule() }
            }
        }
    }
}

/// Calendar dates as YYYY-MM-DD, computed in UTC so day arithmetic never shifts.
enum DateText {
    private static var calendar: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar
    }

    static func adding(days: Int, to text: String) -> String {
        let parts = text.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3, let date = calendar.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2])),
              let shifted = calendar.date(byAdding: .day, value: days, to: date) else { return text }
        let c = calendar.dateComponents([.year, .month, .day], from: shifted)
        return String(format: "%04d-%02d-%02d", c.year!, c.month!, c.day!)
    }

    /// Noon on a YYYY-MM-DD day in this device's calendar, for plotting on a date axis.
    static func day(_ text: String) -> Date? {
        let parts = text.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        return Calendar.current.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2], hour: 12))
    }

    /// "2026-09-01" → "Sep 1, 2026", the style the server uses for dates.
    /// "Nov 2", for the ends of a chart.
    static func short(_ text: String) -> String {
        guard let date = day(text) else { return text }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "MMM d"
        return formatter.string(from: date)
    }

    static func readable(_ text: String) -> String {
        guard let date = day(text) else { return text }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "MMM d, yyyy"
        return formatter.string(from: date)
    }

    /// A date the person picked, as the calendar day they saw (their local calendar).
    static func string(from date: Date) -> String {
        let c = Calendar.current.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", c.year!, c.month!, c.day!)
    }
}
