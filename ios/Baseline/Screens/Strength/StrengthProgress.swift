import Charts
import SwiftUI

struct ExerciseRoute: Hashable {
    let key: String
}

/// Progress → Weightlifting: every exercise you've logged, most recently trained
/// first, each opening its own chart. Every number comes from the server.
struct StrengthProgressPanel: View {
    @Environment(Session.self) private var session
    @State private var overview: StrengthOverview?
    @State private var problem: String?

    var body: some View {
        BlurStack(spacing: Spacing.l) {
            if let overview {
                if overview.exercises.isEmpty {
                    EmptyStateCard(
                        sport: .strength,
                        title: "No weightlifting sessions yet",
                        message: "Tap + to log one: pick the exercises you did, then dial in each set's weight and reps. "
                            + "Each exercise gets its own progress chart, built only from the sets you logged."
                    ) { LogStrengthButton() }
                } else {
                    Text("Your exercises, most recently trained first. Tap one for its chart and the sessions behind it.")
                        .foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                    ForEach(overview.exercises) { summary in
                        NavigationLink(value: ExerciseRoute(key: summary.id)) { ExerciseSummaryCard(summary: summary) }
                            .buttonStyle(.plain)
                    }
                    if !overview.recentRecords.isEmpty {
                        RecordTimeline(title: "Recent records", events: overview.recentRecords, showsExercise: true)
                    }
                    LogStrengthButton(style: .secondary).padding(.top, Spacing.s)
                }
            } else if let problem {
                FormAlert(message: problem)
                Button("Try again") { Task { await load() } }.buttonStyle(.secondary)
            } else {
                ProgressView("Loading your lifts").frame(maxWidth: .infinity, minHeight: 200).scrollBlur(.uniform)
            }
        }
        .scrollBlur(.handledInside)
        .task(id: session.dataVersion) { await load() }
    }

    private func load() async {
        do {
            overview = try await session.strengthOverview()
            problem = nil
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }
}

/// Opens the weightlifting logger in a sheet.
struct LogStrengthButton: View {
    var style: AddTrainingButton.Style = .primary
    @State private var logging = false

    var body: some View {
        Group {
            if style == .primary {
                Button("Log a weightlifting session") { logging = true }.buttonStyle(.primary)
            } else {
                Button("Log a weightlifting session") { logging = true }.buttonStyle(.secondary)
            }
        }
        .sheet(isPresented: $logging) {
            NavigationStack { StrengthLogFlow { logging = false } }
        }
    }
}

private struct ExerciseSummaryCard: View {
    let summary: ExerciseSummary

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(summary.exercise.name).font(Typeface.headline)
                    Text(summary.exercise.primary.joined(separator: ", ")).font(Typeface.caption).foregroundStyle(.inkMuted)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
            }
            HStack(alignment: .bottom, spacing: Spacing.l) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(summary.metric.label).font(Typeface.caption).foregroundStyle(.inkMuted)
                    Text(summary.latest ?? "Not available").font(Typeface.title2).monospacedDigit()
                }
                Spacer(minLength: 0)
                Sparkline(values: summary.sparkline).frame(width: 128, height: 44)
            }
            Text("Last: \(summary.lastSession) · \(summary.lastSets.joined(separator: ", ")) · "
                 + "\(summary.sessions) session\(summary.sessions == 1 ? "" : "s")")
                .font(Typeface.caption).foregroundStyle(.inkMuted)
                .lineLimit(2)
        }
        .card(padding: Spacing.l)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
        .accessibilityHint("Opens the chart and history")
    }
}

/// A tiny line of recent sessions; the latest is the filled point.
private struct Sparkline: View {
    let values: [Double]

    var body: some View {
        if values.count >= 2, let low = values.min(), let high = values.max() {
            let pad = max((high - low) * 0.2, max(abs(high) * 0.02, 0.5))
            Chart {
                ForEach(Array(values.enumerated()), id: \.offset) { index, value in
                    LineMark(x: .value("Session", index), y: .value("Value", value))
                        .interpolationMethod(.linear)
                        .foregroundStyle(Color.chartLine)
                        .lineStyle(StrokeStyle(lineWidth: 1.6, lineCap: .round, lineJoin: .round))
                }
                if let last = values.last {
                    PointMark(x: .value("Session", values.count - 1), y: .value("Value", last))
                        .symbolSize(36)
                        .foregroundStyle(Color.chartLine)
                }
            }
            .chartXAxis(.hidden)
            .chartYAxis(.hidden)
            .chartYScale(domain: (low - pad)...(high + pad))
            .accessibilityHidden(true)
        } else {
            Color.clear.accessibilityHidden(true)
        }
    }
}

// MARK: - One exercise

/// One exercise's progress: a headline, a chart per session, metric and range
/// choices, and every session behind the chart.
struct ExerciseProgressView: View {
    @Environment(Session.self) private var session
    let key: String

    /// The chosen metric is remembered per exercise on this device.
    @AppStorage private var metricKey: String
    @AppStorage("strength.range") private var range = "3m"
    @State private var progress: ExerciseProgress?
    @State private var problem: String?
    @State private var selected: Int?

    init(key: String) {
        self.key = key
        _metricKey = AppStorage(wrappedValue: "", "strength.metric.\(key)")
    }

    private struct LoadKey: Hashable {
        let metric: String
        let range: String
        let dataVersion: Int
    }

    var body: some View {
        Page {
            if let progress {
                content(progress)
            } else if let problem {
                FormAlert(message: problem)
                Button("Try again") { Task { await load() } }.buttonStyle(.secondary)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 200)
            }
        }
        .navigationTitle(progress?.exercise.name ?? "Exercise")
        .navigationBarTitleDisplayMode(.inline)
        .task(id: LoadKey(metric: metricKey, range: range, dataVersion: session.dataVersion)) { await load() }
    }

    private func load() async {
        do {
            let loaded = try await session.exerciseProgress(key: key, metric: metricKey.isEmpty ? nil : metricKey, range: range)
            progress = loaded
            problem = nil
            if selected == nil || !loaded.points.contains(where: { $0.activityId == selected && $0.value != nil }) {
                selected = loaded.points.last(where: { $0.value != nil })?.activityId
            }
        } catch APIError.rejected(_, let fields) where fields["metric"] != nil && !metricKey.isEmpty {
            metricKey = ""  // a remembered metric this exercise doesn't have
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    @ViewBuilder
    private func content(_ progress: ExerciseProgress) -> some View {
        let exercise = progress.exercise
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Text(exercise.name).font(Typeface.title)
            Text("Primary: \(exercise.primary.joined(separator: ", "))").font(Typeface.callout).foregroundStyle(.inkMuted)
            Text("Secondary: \(exercise.secondary.joined(separator: ", "))").font(Typeface.callout).foregroundStyle(.inkMuted)
        }
        .accessibilityElement(children: .combine)
        Label(exercise.howToLog, systemImage: "lightbulb").font(Typeface.callout)
            .fixedSize(horizontal: false, vertical: true)

        if !progress.hasSessions {
            EmptyStateCard(
                sport: .strength,
                title: "No \(exercise.name.lowercased()) yet",
                message: "Log a session with this exercise and its chart starts here."
            ) { LogStrengthButton() }
        } else {
            headline(progress)
            let plotted = progress.points.filter { $0.value != nil }
            if progress.points.isEmpty {
                Text("Nothing logged in the \(progress.rangeLabel). Choose a longer range.")
                    .foregroundStyle(.inkMuted).card(padding: Spacing.l)
            } else if plotted.isEmpty {
                Text(progress.metrics.first { $0.key == progress.metric.key }?.reason
                     ?? "This measurement isn't available for these sessions.")
                    .foregroundStyle(.inkMuted).card(padding: Spacing.l)
            } else {
                DatedLineChart(
                    points: plotted.compactMap { point in
                        guard let value = point.value, let day = point.day else { return nil }
                        return DatedPoint(id: point.activityId, day: day, value: value, display: point.display ?? "", label: point.label)
                    },
                    unit: progress.metric.unit,
                    allowsNegativeFloor: progress.metric.kind == "weight",
                    selected: $selected
                )
                .accessibilityLabel("\(progress.metric.label) by session, \(progress.metric.unit)")
                if let point = progress.points.first(where: { $0.activityId == selected }) {
                    SelectedSessionCard(point: point)
                }
            }

            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Metric").font(Typeface.label).accessibilityAddTraits(.isHeader)
                FlowLayout {
                    ForEach(progress.metrics) { option in
                        Chip(title: option.label, selected: option.key == progress.metric.key, dimmed: !option.available) {
                            metricKey = option.key
                        }
                        .accessibilityHint(option.available ? "" : "No data for this yet")
                    }
                }
            }
            ForEach(progress.disclosures, id: \.self) {
                Text($0).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            if let records = progress.repRecords {
                RepRecordTable(records: records)
            }
            if !progress.records.isEmpty {
                RecordTimeline(title: "Record timeline", events: progress.records, showsExercise: false)
            }
            history(progress)
            DisclosureGroup("How this is calculated") {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text(progress.metric.definition)
                    Text("Each point is one session, on its local date. Only this exercise's sets count; exercises are never combined.")
                    Text("Calculation \(progress.calculationVersion) · exercises \(progress.libraryVersion)").foregroundStyle(.inkMuted)
                }
                .font(Typeface.callout)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, Spacing.s)
            }
            .font(Typeface.callout)
        }
    }

    private func headline(_ progress: ExerciseProgress) -> some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                if let headline = progress.headline {
                    Text(headline.label).font(Typeface.callout).foregroundStyle(.inkMuted)
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                        Text(headline.display).font(Typeface.figure).monospacedDigit()
                        Text(headline.date).font(Typeface.body).foregroundStyle(Color.chartLine)
                    }
                    if let change = headline.change { Text(change).monospacedDigit() }
                    if let best = headline.best { Text(best).font(Typeface.callout).foregroundStyle(.inkMuted) }
                } else {
                    Text(progress.metric.label).font(Typeface.callout).foregroundStyle(.inkMuted)
                    Text("Not available").font(Typeface.figure)
                }
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: Spacing.s)
            Menu {
                ForEach(progress.ranges) { option in
                    Button { range = option.key } label: {
                        if option.key == progress.range { Label(option.label.capitalizedFirst, systemImage: "checkmark") }
                        else { Text(option.label.capitalizedFirst) }
                    }
                }
            } label: {
                HStack(spacing: Spacing.xs) {
                    Text(progress.rangeLabel.capitalizedFirst)
                    Image(systemName: "chevron.down").font(.footnote.weight(.semibold))
                }
                .font(Typeface.callout)
                .foregroundStyle(Color.chartLine)
                .frame(minHeight: Metrics.touch)
            }
            .accessibilityLabel("Range: \(progress.rangeLabel)")
        }
    }

    private func history(_ progress: ExerciseProgress) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Eyebrow("History").padding(.bottom, Spacing.s)
            Rule()
            ForEach(progress.history) { point in
                NavigationLink(value: point.activityId) {
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(alignment: .firstTextBaseline) {
                            Text("\(point.label) · \(point.name)")
                            Spacer()
                            Text(point.display ?? "—").monospacedDigit()
                        }
                        Text(point.sets.joined(separator: " · ")).font(Typeface.caption).foregroundStyle(.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                        if let reason = point.missingReason {
                            Text(reason).font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                    }
                    .padding(.vertical, Spacing.m)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .overlay(alignment: .bottom) { Rule() }
                .accessibilityElement(children: .combine)
            }
            if progress.history.isEmpty {
                Text("No sessions in the \(progress.rangeLabel).").font(Typeface.callout).foregroundStyle(.inkMuted)
                    .padding(.vertical, Spacing.m)
            }
        }
    }
}

/// The heaviest weight actually lifted for at least 1, 3, 5, 8, and 10 reps.
/// Recorded lifts only, so it never mixes estimates with what was lifted.
private struct RepRecordTable: View {
    let records: [RepRecord]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Eyebrow("Rep records").padding(.bottom, Spacing.s)
            HStack(spacing: Spacing.s) {
                ForEach(records) { record in
                    VStack(spacing: 2) {
                        Text(record.label).font(Typeface.caption).foregroundStyle(.inkMuted)
                        Text(record.weight ?? "—").font(Typeface.headline).monospacedDigit()
                            .lineLimit(1).minimumScaleFactor(0.7)
                        Text(record.date ?? " ").font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, Spacing.m)
                    .background(record.weight == nil ? Color.clear : Color.surface, in: .rect(cornerRadius: 6))
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.white.opacity(record.weight == nil ? 0.12 : 0), lineWidth: 1))
                    .accessibilityElement(children: .combine)
                }
            }
            Text("The heaviest weight you actually lifted for at least that many reps. Recorded lifts only, never estimated.")
                .font(Typeface.caption).foregroundStyle(.inkMuted).padding(.top, Spacing.s)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// Sessions that set a record, newest first, each opening its session.
private struct RecordTimeline: View {
    let title: String
    let events: [RecordEvent]
    let showsExercise: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Eyebrow(title).padding(.bottom, Spacing.s)
            ForEach(Array(events.enumerated()), id: \.element.id) { index, event in
                NavigationLink(value: event.activityId) {
                    HStack(alignment: .top, spacing: Spacing.m) {
                        VStack(spacing: 0) {
                            Image(systemName: "trophy.fill").font(.system(size: 12)).foregroundStyle(Color.chartLine)
                                .frame(width: 24, height: 24)
                                .background(Color.chartLine.opacity(0.14), in: .circle)
                            if index < events.count - 1 {
                                Rectangle().fill(Color.white.opacity(0.12)).frame(width: 1).frame(maxHeight: .infinity)
                            }
                        }
                        VStack(alignment: .leading, spacing: 2) {
                            Text(showsExercise ? "\(event.exercise): \(event.record)" : event.record).font(Typeface.headline)
                            Text("\(event.label) · \(event.detail)").font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                        .padding(.bottom, Spacing.m)
                        Spacer(minLength: 0)
                    }
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityElement(children: .combine)
            }
        }
    }
}

private struct SelectedSessionCard: View {
    let point: ExercisePoint

    var body: some View {
        NavigationLink(value: point.activityId) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                HStack(alignment: .firstTextBaseline) {
                    Text("\(point.label) · \(point.name)").font(Typeface.headline)
                    Spacer()
                    Text(point.display ?? "—").monospacedDigit()
                }
                ForEach(Array(point.sets.enumerated()), id: \.offset) { index, set in
                    HStack {
                        Text("Set \(index + 1)").foregroundStyle(.inkMuted)
                        Spacer()
                        Text(set).monospacedDigit()
                    }
                    .font(Typeface.callout)
                }
                HStack(spacing: Spacing.xs) {
                    Text("View session")
                    Image(systemName: "chevron.right").font(.caption.weight(.semibold))
                }
                .font(Typeface.callout)
                .underline()
            }
            .card()
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
    }
}

extension String {
    /// "last 3 months" → "Last 3 months".
    var capitalizedFirst: String { prefix(1).uppercased() + dropFirst() }
}
