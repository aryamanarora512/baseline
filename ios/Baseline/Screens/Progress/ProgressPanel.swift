import Charts
import SwiftUI

/// The Progress tab's panel for one sport: range, headline, weekly chart, the
/// selected week's evidence, metric chips, and an observation. Every number
/// comes from the server; this view only lays it out.
struct ProgressPanel: View {
    @Environment(Session.self) private var session
    let sport: SportView

    /// The chosen metric is remembered per sport on this device.
    @AppStorage private var metricKey: String
    @State private var range = "12w"
    @State private var context: String?
    @State private var includeIndoor = true
    @State private var showMean = false
    @State private var showTable = false
    @State private var series: ProgressSeries?
    @State private var problem: String?
    @State private var loading = false
    @State private var pinnedWeek: String?
    @State private var evidenceWeek: String?

    init(sport: SportView) {
        self.sport = sport
        _metricKey = AppStorage(wrappedValue: "", "progress.metric.\(sport.rawValue)")
    }

    private var query: ProgressQuery {
        ProgressQuery(sport: sport.rawValue, metric: metricKey, range: range, context: context, includeIndoor: includeIndoor)
    }

    private static let ranges = [("8w", "8 wk"), ("12w", "12 wk"), ("6m", "6 mo"), ("1y", "1 yr")]

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            if let series, series.hasActivities {
                panel(series)
            } else if let series, !series.hasActivities {
                EmptyProgressCard(sport: sport, nouns: series.metric)
            } else if let problem {
                FormAlert(message: problem)
                Button("Try again") { Task { await load() } }.buttonStyle(.secondary)
            } else {
                ProgressView("Loading your training").frame(maxWidth: .infinity, minHeight: 200)
            }
        }
        .task(id: LoadKey(query: query, dataVersion: session.dataVersion)) { await load() }
        .sheet(item: Binding(get: { evidenceWeek.map(IdentifiedString.init) }, set: { evidenceWeek = $0?.value })) { week in
            WeekEvidenceSheet(query: query, start: week.value)
        }
    }

    private func load() async {
        loading = true
        defer { loading = false }
        do {
            let result = try await session.progress(query)
            series = result
            problem = nil
            context = result.context
            if pinnedWeek == nil || !result.weeks.contains(where: { $0.start == pinnedWeek }) {
                pinnedWeek = result.weeks.dropLast().last?.start  // last complete week
            }
        } catch APIError.rejected(_, let fields) where fields["metric"] != nil && !metricKey.isEmpty {
            metricKey = ""  // a remembered metric that no longer exists for this sport
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    @ViewBuilder
    private func panel(_ series: ProgressSeries) -> some View {
        HStack(spacing: Spacing.s) {
            ForEach(Self.ranges, id: \.0) { key, label in
                Chip(title: label, selected: range == key) { range = key }
                    .accessibilityLabel("Show \(label)")
            }
            Spacer(minLength: 0)
            if loading { ProgressView().accessibilityLabel("Updating") }
        }

        HeadlineView(headline: series.headline)

        let option = series.metrics.first { $0.key == series.metric.key }
        if let option, !option.available {
            Text(option.reason ?? "This measurement isn't available for these activities.")
                .foregroundStyle(.inkMuted)
                .padding(Spacing.l)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(.surface, in: .rect(cornerRadius: Metrics.radius))
                .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.rule, lineWidth: 1))
        } else {
            WeeklyChart(series: series, showMean: showMean, pinnedWeek: $pinnedWeek)
            if let week = series.weeks.first(where: { $0.start == pinnedWeek }) {
                SelectedWeekCard(week: week, series: series) { evidenceWeek = week.start }
            }
        }

        VStack(alignment: .leading, spacing: Spacing.s) {
            Text("Metric").font(Typeface.label).accessibilityAddTraits(.isHeader)
            MetricChips(options: series.metrics, selected: series.metric.key) { metricKey = $0 }
        }

        controls(series)

        if let observation = series.observation {
            Text(observation).fixedSize(horizontal: false, vertical: true)
        }
        ForEach(series.disclosures, id: \.self) { Text($0).font(Typeface.callout).foregroundStyle(.inkMuted) }
        if !series.summaries.isEmpty {
            DisciplineDistances(summaries: series.summaries)
        }

        if showTable {
            WeekTable(series: series) { evidenceWeek = $0 }
        }

        AddTrainingButton(style: .secondary)

        VStack(alignment: .leading, spacing: Spacing.xs) {
            HStack {
                Text("Review this week").font(Typeface.headline)
                Spacer()
                Text("NOT AVAILABLE YET").font(Typeface.caption).tracking(0.8).foregroundStyle(.inkMuted)
            }
            Text("Up to three observations about your week, each linked to its sessions, once check-ins exist.")
                .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.vertical, Spacing.m)
        .overlay(alignment: .top) { Rule() }
        .overlay(alignment: .bottom) { Rule() }
        .accessibilityElement(children: .combine)

        DisclosureGroup("How this is calculated") {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text(series.metric.definition)
                Text("Weeks start on \(series.weekStartsOn.capitalized) in \(series.timeZone.replacingOccurrences(of: "_", with: " ")). "
                     + "Each activity belongs to the week of its local start date. A week with nothing recorded "
                     + "isn't assumed to be a rest week.")
                Text("Calculation \(series.calculationVersion)").foregroundStyle(.inkMuted)
            }
            .font(Typeface.callout)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.top, Spacing.s)
        }
        .font(Typeface.callout)
    }

    @ViewBuilder
    private func controls(_ series: ProgressSeries) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            if let label = series.filters.indoorLabel, series.filters.includeIndoor != nil {
                Toggle(isOn: $includeIndoor) { Text(label) }.toggleStyle(CheckboxToggleStyle())
            }
            if series.metric.kind == "pace", series.contexts.count > 1 {
                Menu {
                    ForEach(series.contexts) { option in
                        Button("\(option.label) (\(option.sessions))") { context = option.key }
                    }
                } label: {
                    HStack {
                        Text("Pool: \(series.contexts.first { $0.key == series.context }?.label ?? "")")
                        Image(systemName: "chevron.up.chevron.down").font(.footnote).accessibilityHidden(true)
                    }
                    .frame(minHeight: 48)
                }
                .accessibilityHint("Pace is only calculated within one pool setup")
            }
            if series.metric.kind != "pace", let label = series.rollingMeanLabel {
                Toggle(isOn: $showMean) { Text("Show \(label)") }.toggleStyle(CheckboxToggleStyle())
            }
            Toggle(isOn: $showTable) { Text("Show weeks as a table") }.toggleStyle(CheckboxToggleStyle())
        }
        .font(Typeface.callout)
    }
}

private struct LoadKey: Hashable {
    let query: ProgressQuery
    let dataVersion: Int
}

/// Wraps a String so it can drive `.sheet(item:)`.
struct IdentifiedString: Identifiable {
    let value: String
    var id: String { value }
}

private struct HeadlineView: View {
    let headline: Headline

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Text(headline.label).font(Typeface.callout).foregroundStyle(.inkMuted)
            Text(headline.display).font(Typeface.title).monospacedDigit()
            Text(headline.period).font(Typeface.callout)
            if let change = headline.change {
                Text(change).font(Typeface.callout).foregroundStyle(.inkMuted).monospacedDigit()
            }
            if let current = headline.current {
                Text("\(current.label): \(current.display)").font(Typeface.callout).foregroundStyle(.inkMuted).monospacedDigit()
            }
        }
        .accessibilityElement(children: .combine)
    }
}

private struct WeeklyChart: View {
    let series: ProgressSeries
    let showMean: Bool
    @Binding var pinnedWeek: String?
    @State private var touched: String?

    private static let disciplineColors: KeyValuePairs<String, Color> = ["Swim": .slate, "Bike": .sage, "Run": .rust]

    private var tickWeeks: [String] {
        let step = max(1, Int((Double(series.weeks.count) / 5).rounded(.up)))
        return series.weeks.enumerated().filter { $0.offset % step == 0 }.map(\.element.start)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            chart
                .chartXSelection(value: $touched)
                .onChange(of: touched) { _, week in if let week { pinnedWeek = week } }
                .chartXAxis {
                    AxisMarks(values: tickWeeks) { value in
                        AxisValueLabel {
                            if let start = value.as(String.self), let week = series.weeks.first(where: { $0.start == start }) {
                                Text(week.label).font(Typeface.caption)
                            }
                        }
                    }
                }
                .chartYAxis {
                    AxisMarks(position: .leading) { value in
                        AxisGridLine().foregroundStyle(Color.rule)
                        AxisValueLabel {
                            if let number = value.as(Double.self) {
                                Text(axisLabel(number)).font(Typeface.caption).monospacedDigit()
                            }
                        }
                    }
                }
                // Every week in the range stays on the axis, including weeks with nothing
                // recorded, so the spacing between bars is real time.
                .chartXScale(domain: series.weeks.map(\.start))
                .frame(height: 220)
                .accessibilityLabel("\(series.metric.label) by week, \(series.metric.unit)")

            legend
        }
    }

    @ViewBuilder
    private var chart: some View {
        if series.metric.kind == "stacked" {
            Chart {
                ForEach(series.weeks) { week in
                    ForEach(week.segments, id: \.key) { segment in
                        BarMark(x: .value("Week", week.start), y: .value(series.metric.unit, segment.value ?? 0))
                            .foregroundStyle(by: .value("Discipline", segment.label))
                            .opacity(week.inProgress ? 0.4 : 1)
                            .accessibilityLabel("\(week.period), \(segment.label)")
                            .accessibilityValue(segment.display)
                    }
                    meanMark(week)
                    pinMark(week)
                }
            }
            .chartForegroundStyleScale(Self.disciplineColors)
            .chartLegend(.hidden)
        } else {
            Chart {
                ForEach(series.weeks) { week in
                    if let value = week.value {
                        if series.metric.kind == "pace" {
                            PointMark(x: .value("Week", week.start), y: .value("Pace", value))
                                .symbolSize(80)
                                .foregroundStyle(week.inProgress ? Color.slate.opacity(0.4) : Color.slate)
                                .accessibilityLabel(week.period)
                                .accessibilityValue(week.display + (week.inProgress ? ", week in progress" : ""))
                        } else {
                            BarMark(x: .value("Week", week.start), y: .value(series.metric.unit, value))
                                .foregroundStyle(week.inProgress ? Color.slate.opacity(0.4) : Color.slate)
                                .accessibilityLabel(week.period)
                                .accessibilityValue(week.display + (week.inProgress ? ", week in progress" : ""))
                        }
                    }
                    meanMark(week)
                    pinMark(week)
                }
            }
            // Pace has no meaningful zero, so the axis fits the observations.
            .chartYScale(domain: .automatic(includesZero: series.metric.kind != "pace"))
        }
    }

    @ChartContentBuilder
    private func meanMark(_ week: ProgressWeek) -> some ChartContent {
        if showMean, let mean = week.rollingMean {
            LineMark(x: .value("Week", week.start), y: .value("Mean", mean), series: .value("Line", "mean"))
                .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [5, 3]))
                .foregroundStyle(Color.ink)
                .accessibilityLabel("\(week.period), 4-week mean")
                .accessibilityValue(week.rollingMeanDisplay ?? "")
        }
    }

    @ChartContentBuilder
    private func pinMark(_ week: ProgressWeek) -> some ChartContent {
        if week.start == pinnedWeek {
            // A thin dashed line marks the selected week; shading is reserved for "in progress".
            RuleMark(x: .value("Week", week.start))
                .foregroundStyle(Color.ink.opacity(0.6))
                .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                .accessibilityHidden(true)
        }
    }

    private var legend: some View {
        FlowLayout(spacing: Spacing.m) {
            if series.metric.kind == "stacked" {
                ForEach(Array(Self.disciplineColors), id: \.key) { label, color in
                    HStack(spacing: Spacing.xs) {
                        Rectangle().fill(color).frame(width: 12, height: 12)
                        Text(label)
                    }
                }
            }
            HStack(spacing: Spacing.xs) {
                Rectangle().fill(Color.slate.opacity(0.4)).frame(width: 12, height: 12)
                Text("Lighter: week in progress")
            }
            HStack(spacing: Spacing.xs) {
                Rectangle().stroke(style: StrokeStyle(lineWidth: 1, dash: [3, 3])).frame(width: 1, height: 12)
                Text("Dashed line: selected week")
            }
            if showMean, series.metric.kind != "pace" {
                HStack(spacing: Spacing.xs) {
                    Rectangle().fill(Color.ink).frame(width: 14, height: 1.5)
                    Text("Dashed: \(series.rollingMeanLabel ?? "")")
                }
            }
            if series.metric.kind == "pace" {
                Text("Lower is faster")
            }
        }
        .font(Typeface.caption)
        .foregroundStyle(.inkMuted)
        .accessibilityElement(children: .combine)
    }

    private func axisLabel(_ number: Double) -> String {
        if series.metric.kind == "pace" {
            let total = Int(number.rounded())
            return String(format: "%d:%02d", total / 60, total % 60)
        }
        return number.formatted(.number.precision(.fractionLength(0...1)))
    }
}

private struct SelectedWeekCard: View {
    let week: ProgressWeek
    let series: ProgressSeries
    let viewActivities: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            HStack(alignment: .firstTextBaseline) {
                Text(week.period).font(Typeface.headline)
                if week.inProgress {
                    Text("IN PROGRESS").font(Typeface.caption).tracking(1).foregroundStyle(.inkMuted)
                }
                Spacer()
                Text(week.display).monospacedDigit()
            }
            ForEach(week.segments, id: \.key) { segment in
                HStack {
                    Text(segment.label).foregroundStyle(.inkMuted)
                    Spacer()
                    Text(segment.display).monospacedDigit()
                }
                .font(Typeface.callout)
            }
            if let mean = week.rollingMeanDisplay, let label = series.rollingMeanLabel {
                Text("\(label): \(mean)").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            ForEach(week.notes, id: \.self) { Text($0).font(Typeface.callout).foregroundStyle(.inkMuted) }
            if week.activityCount > 0 {
                Button("View activities (\(week.activityCount))", action: viewActivities)
                    .buttonStyle(.quiet)
            }
        }
        .padding(Spacing.l)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.surface, in: .rect(cornerRadius: Metrics.radius))
        .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.rule, lineWidth: 1))
        .accessibilityElement(children: .contain)
    }
}

/// Up to four chips; more than that collapse into a "More metrics" menu.
private struct MetricChips: View {
    let options: [MetricOption]
    let selected: String
    let choose: (String) -> Void

    var body: some View {
        let visible = options.count > 4 ? Array(options.prefix(3)) : options
        let overflow = options.count > 4 ? Array(options.dropFirst(3)) : []
        FlowLayout {
            ForEach(visible) { option in
                Chip(title: option.label, selected: option.key == selected, dimmed: !option.available) { choose(option.key) }
                    .accessibilityHint(option.available ? "" : "No data for this yet")
            }
            if !overflow.isEmpty {
                Menu("More metrics") {
                    ForEach(overflow) { option in Button(option.label) { choose(option.key) } }
                }
                .font(Typeface.callout)
                .frame(minHeight: 40)
            }
        }
    }
}

private struct DisciplineDistances: View {
    let summaries: [DisciplineSummary]

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text("Distance by discipline").font(Typeface.label).accessibilityAddTraits(.isHeader)
            ForEach(summaries) { summary in
                HStack {
                    Text(summary.label).foregroundStyle(.inkMuted)
                    Spacer()
                    Text(summary.display).monospacedDigit()
                }
                .font(Typeface.callout)
                .accessibilityElement(children: .combine)
            }
            Text("Each sport keeps its own unit. Distances aren't added together.")
                .font(Typeface.caption).foregroundStyle(.inkMuted)
        }
    }
}

/// The accessible alternative to the chart: every week, its value, and a link to its evidence.
private struct WeekTable: View {
    let series: ProgressSeries
    let open: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(series.weeks.reversed()) { week in
                Button { open(week.start) } label: {
                    HStack(alignment: .firstTextBaseline) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(week.period + (week.inProgress ? " (in progress)" : ""))
                            Text(week.activityCount == 1 ? "1 activity" : "\(week.activityCount) activities")
                                .font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                        Spacer()
                        Text(week.display).monospacedDigit()
                    }
                    .font(Typeface.callout)
                    .padding(.vertical, Spacing.m)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .disabled(week.activityCount == 0)
                .overlay(alignment: .bottom) { Rule() }
            }
        }
    }
}

private struct EmptyProgressCard: View {
    let sport: SportView
    let nouns: MetricInfo

    private static let copy: [SportView: String] = [
        .cycling: "Once you add rides, you'll see weekly distance and time here, with power where your files include it.",
        .running: "Once you add runs, you'll see weekly distance and time here.",
        .swimming: "Once you add swims, you'll see weekly distance and active pace, with pool or open-water context.",
        .triathlon: "Once you add sessions, you'll see swim, bike, and run time week by week on one chart.",
    ]

    var body: some View {
        EmptyStateCard(
            sport: sport,
            title: "No \(sport.label.lowercased()) sessions yet",
            message: (Self.copy[sport] ?? "") + " Every number will link to the sessions it came from."
        ) {
            AddTrainingButton()
        }
    }
}
