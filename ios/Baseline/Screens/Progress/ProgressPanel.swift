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
        BlurStack(spacing: Spacing.xl) {
            if let series, series.hasActivities {
                panel(series)
            } else if let series, !series.hasActivities {
                EmptyProgressCard(sport: sport, nouns: series.metric)
            } else if let problem {
                FormAlert(message: problem)
                Button("Try again") { Task { await load() } }.buttonStyle(.secondary)
            } else {
                ProgressView("Loading your training").frame(maxWidth: .infinity, minHeight: 200).scrollBlur(.uniform)
            }
        }
        .scrollBlur(.handledInside)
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
            if loading { Text("Updating…").font(Typeface.caption).foregroundStyle(.inkMuted) }
        }

        HeadlineView(headline: series.headline)

        let option = series.metrics.first { $0.key == series.metric.key }
        if let option, !option.available {
            Text(option.reason ?? "This measurement isn't available for these activities.")
                .foregroundStyle(.inkMuted)
                .card(padding: Spacing.l)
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
        .scrollBlur(.uniform)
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
            Text(headline.display).font(Typeface.figure).monospacedDigit()
            Text(headline.period).font(Typeface.body)
            if let change = headline.change {
                Text(change).font(Typeface.body).monospacedDigit()
            }
            if let current = headline.current {
                Text("\(current.label): \(current.display)").font(Typeface.callout).monospacedDigit()
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// Weekly values as a connected line with an area fill, in the style of the design
/// reference. Straight segments only (no smoothing), and the line breaks at any
/// week with nothing recorded, so it never draws a value that wasn't measured.
/// The week in progress is a faded, unconnected point so a partial week can't
/// read as a drop.
private struct WeeklyChart: View {
    let series: ProgressSeries
    let showMean: Bool
    @Binding var pinnedWeek: String?
    @State private var touched: String?

    private struct Point: Identifiable {
        let week: ProgressWeek
        let value: Double
        let run: Int
        var id: String { week.start }
    }

    private var isPace: Bool { series.metric.kind == "pace" }

    /// Complete weeks with a value, numbered into runs separated by weeks without one.
    private var points: [Point] {
        var run = 0
        var out: [Point] = []
        var lastHadValue = false
        for week in series.weeks where !week.inProgress {
            if let value = week.value {
                out.append(Point(week: week, value: value, run: run))
                lastHadValue = true
            } else {
                if lastHadValue { run += 1 }
                lastHadValue = false
            }
        }
        return out
    }

    private var inProgressPoint: (week: ProgressWeek, value: Double)? {
        guard let week = series.weeks.last, week.inProgress, let value = week.value else { return nil }
        return (week, value)
    }

    /// Height of the chart's plot area in points (the 205-point frame minus x-axis labels).
    private static let plotHeight: Double = 184
    /// Space above a point that its value label occupies, in points.
    private static let labelClearance: Double = 34

    /// A rounded step for the y-axis: 1, 2, 2.5, or 5 times a power of ten.
    private var yStep: Double? {
        guard !isPace, let top = (points.map(\.value) + [inProgressPoint?.value ?? 0]).max(), top > 0 else { return nil }
        let raw = top * 1.35 / 3
        let magnitude = pow(10, floor(log10(raw)))
        return [1, 2, 2.5, 5, 10].map { $0 * magnitude }.first { $0 >= raw } ?? raw
    }

    private var yDomain: ClosedRange<Double> {
        let values = points.map(\.value) + [inProgressPoint?.value].compactMap { $0 }
        guard let low = values.min(), let high = values.max() else { return 0...1 }
        if let step = yStep {
            return 0...(ceil(high * 1.35 / step) * step)
        }
        // Pace: fit the observations with some room above for the value label.
        let pad = max((high - low) * 0.25, 3)
        return (low - pad)...(high + pad * 2)
    }

    private var yTicks: AxisMarkValues {
        if let step = yStep { return .stride(by: step) }
        return .automatic
    }

    /// The parts of the selected week's dashed line that don't cross its label:
    /// from zero up to the point, and from above the label to the top.
    private func markerSegments(for value: Double) -> [ClosedRange<Double>] {
        guard let step = yStep, let top = (points.map(\.value) + [inProgressPoint?.value ?? 0]).max() else { return [] }
        let maximum = ceil(top * 1.35 / step) * step
        let gap = maximum * Self.labelClearance / Self.plotHeight
        var segments = [0...value]
        if value + gap < maximum { segments.append((value + gap)...maximum) }
        return segments
    }

    private var tickWeeks: [String] {
        let step = max(1, Int((Double(series.weeks.count) / 5).rounded(.up)))
        return series.weeks.enumerated().filter { $0.offset % step == 0 }.map(\.element.start)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            chart
                .frame(height: 205)
                .accessibilityLabel("\(series.metric.label) by week, \(series.metric.unit)")
            legend
        }
    }

    private var chart: some View {
        Chart {
            ForEach(points) { point in
                LineMark(
                    x: .value("Week", point.week.start),
                    y: .value(series.metric.unit, point.value),
                    series: .value("Run", "line-\(point.run)")
                )
                .interpolationMethod(.linear)
                .foregroundStyle(Color.chartLine)
                .lineStyle(StrokeStyle(lineWidth: 1.8, lineCap: .round, lineJoin: .round))
                .accessibilityHidden(true)
            }

            if showMean {
                ForEach(series.weeks.filter { $0.rollingMean != nil }) { week in
                    LineMark(
                        x: .value("Week", week.start),
                        y: .value("Mean", week.rollingMean ?? 0),
                        series: .value("Run", "mean")
                    )
                    .interpolationMethod(.linear)
                    .foregroundStyle(Color.ink.opacity(0.7))
                    .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [5, 4]))
                    .accessibilityLabel("\(week.period), 4-week mean")
                    .accessibilityValue(week.rollingMeanDisplay ?? "")
                }
            }

            // Dashed line through the selected week, broken where its value label sits
            // (as in the design reference), so it never runs through the text.
            if let selected = points.first(where: { $0.week.start == pinnedWeek }) {
                ForEach(Array(markerSegments(for: selected.value).enumerated()), id: \.offset) { _, segment in
                    RuleMark(x: .value("Week", selected.week.start),
                             yStart: .value("From", segment.lowerBound), yEnd: .value("To", segment.upperBound))
                        .foregroundStyle(Color.ink.opacity(0.75))
                        .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                        .accessibilityHidden(true)
                }
            }

            ForEach(points) { point in
                let isSelected = point.week.start == pinnedWeek
                PointMark(x: .value("Week", point.week.start), y: .value(series.metric.unit, point.value))
                    .symbol { PointSymbol(selected: isSelected) }
                    .annotation(position: .top, spacing: 6, overflowResolution: .init(x: .fit(to: .chart), y: .disabled)) {
                        if isSelected {
                            Text(point.week.display).font(Typeface.callout).foregroundStyle(.ink).monospacedDigit()
                        }
                    }
                    .accessibilityLabel(point.week.period)
                    .accessibilityValue(point.week.display)
            }

            if let current = inProgressPoint {
                PointMark(x: .value("Week", current.week.start), y: .value(series.metric.unit, current.value))
                    .symbol { InProgressSymbol() }
                    .accessibilityLabel(current.week.period)
                    .accessibilityValue("\(current.week.display), week in progress")
            }
        }
        // Every week in the range stays on the axis, including weeks with nothing
        // recorded, so the spacing between points is real time.
        .chartXScale(domain: series.weeks.map(\.start))
        // Volume starts at zero and tops out at a round number with room for the value
        // label; pace has no meaningful zero, so its axis fits the data.
        .chartYScale(domain: yDomain)
        .chartXSelection(value: $touched)
        .onChange(of: touched) { _, week in
            if let week, points.contains(where: { $0.week.start == week }) { pinnedWeek = week }
        }
        .chartXAxis {
            AxisMarks(values: tickWeeks) { value in
                AxisGridLine(centered: true, stroke: StrokeStyle(lineWidth: 1)).foregroundStyle(Color.ink.opacity(0.16))
                AxisValueLabel(centered: true) {
                    if let start = value.as(String.self), let week = series.weeks.first(where: { $0.start == start }) {
                        Text(week.label).font(Typeface.axis).foregroundStyle(.ink).fixedSize()
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading, values: yTicks) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [3, 2.5])).foregroundStyle(Color.ink.opacity(0.22))
                AxisValueLabel {
                    if let number = value.as(Double.self) {
                        Text(axisLabel(number)).font(Typeface.axis).foregroundStyle(.ink).monospacedDigit()
                    }
                }
            }
        }
        .chartPlotStyle { plot in
            plot.overlay(alignment: .bottom) {
                if !isPace { Rectangle().fill(Color.ink.opacity(0.25)).frame(height: 1) }
            }
        }
        .chartBackground { proxy in
            if !isPace { LineGlow(proxy: proxy, runs: runs) }
        }
    }

    /// Plot positions of each connected run of points.
    private var runs: [[(x: String, y: Double)]] {
        Dictionary(grouping: points, by: \.run).sorted { $0.key < $1.key }.map { $0.value.map { ($0.week.start, $0.value) } }
    }

    private var legend: some View {
        FlowLayout(spacing: Spacing.l) {
            HStack(spacing: Spacing.s) {
                LegendLine()
                Text("Weekly \(series.metric.label.lowercased())")
            }
            if inProgressPoint != nil {
                HStack(spacing: Spacing.s) {
                    InProgressSymbol()
                    Text("Week in progress")
                }
            }
            if showMean, !isPace, let label = series.rollingMeanLabel {
                HStack(spacing: Spacing.s) {
                    Rectangle().stroke(style: StrokeStyle(lineWidth: 1.5, dash: [5, 4])).frame(width: 28, height: 0)
                        .foregroundStyle(Color.ink.opacity(0.7))
                    Text(label.prefix(1).uppercased() + label.dropFirst())
                }
            }
            if isPace {
                Text("Lower is faster")
            }
        }
        .font(Typeface.callout)
        .foregroundStyle(.ink)
        .accessibilityElement(children: .combine)
    }

    private func axisLabel(_ number: Double) -> String {
        if isPace {
            let total = Int(number.rounded())
            return String(format: "%d:%02d", total / 60, total % 60)
        }
        return number.formatted(.number.precision(.fractionLength(0...1)))
    }
}

/// The orange fill under the line. It fades with distance *below the line* (not
/// across the whole chart), fitted to the design reference: about 55% opacity at
/// the line, gone roughly 90 points below. Drawn as thin bands that follow the
/// line's shape and are clipped to the area between the line and zero.
private struct LineGlow: View {
    let proxy: ChartProxy
    let runs: [[(x: String, y: Double)]]

    private static let reach: CGFloat = 90
    private static let step: CGFloat = 2

    var body: some View {
        GeometryReader { geometry in
            if let plotFrame = proxy.plotFrame {
                let origin = geometry[plotFrame].origin
                Canvas { context, _ in
                    guard let zero = proxy.position(forY: 0.0) else { return }
                    let baseline = origin.y + zero
                    for run in runs {
                        let line = run.compactMap { point -> CGPoint? in
                            guard let x = proxy.position(forX: point.x), let y = proxy.position(forY: point.y) else { return nil }
                            return CGPoint(x: origin.x + x, y: origin.y + y)
                        }
                        guard line.count >= 2, let first = line.first, let last = line.last else { continue }
                        // addLines starts a new sub-path, so the whole outline goes in one call.
                        var area = Path()
                        area.addLines([CGPoint(x: first.x, y: baseline)] + line + [CGPoint(x: last.x, y: baseline)])
                        area.closeSubpath()
                        context.drawLayer { layer in
                            layer.clip(to: area)
                            var offset: CGFloat = 0
                            while offset < Self.reach {
                                // One closed strip: the line shifted down by `offset`, back along the
                                // line shifted by `offset + step`.
                                let top = line.map { CGPoint(x: $0.x, y: $0.y + offset) }
                                let bottom = line.reversed().map { CGPoint(x: $0.x, y: $0.y + offset + Self.step) }
                                var band = Path()
                                band.addLines(top + bottom)
                                band.closeSubpath()
                                let opacity = 0.55 * pow(1 - (offset + Self.step / 2) / Self.reach, 1.4)
                                layer.fill(band, with: .color(Color.chartLine.opacity(opacity)))
                                offset += Self.step
                            }
                        }
                    }
                }
            }
        }
        .accessibilityHidden(true)
    }
}

/// Hollow navy-centred point; the selected week becomes a filled orange point with a glow.
private struct PointSymbol: View {
    let selected: Bool

    var body: some View {
        if selected {
            ZStack {
                Circle().fill(Color.chartLine.opacity(0.3)).frame(width: 24, height: 24).blur(radius: 0.6)
                Circle().fill(Color.chartLine).frame(width: 13, height: 13)
            }
        } else {
            Circle()
                .fill(Color.chartPoint)
                .frame(width: 9.5, height: 9.5)
                .overlay(Circle().stroke(Color.chartLine, lineWidth: 1.7))
        }
    }
}

private struct InProgressSymbol: View {
    var body: some View {
        Circle()
            .stroke(Color.chartLine.opacity(0.7), style: StrokeStyle(lineWidth: 1.5, dash: [2.5, 2]))
            .frame(width: 9.5, height: 9.5)
    }
}

/// The legend's line-with-point swatch.
private struct LegendLine: View {
    var body: some View {
        ZStack {
            Rectangle().fill(Color.chartLine).frame(width: 34, height: 1.8)
            Circle()
                .fill(Color.chartPoint)
                .frame(width: 9.5, height: 9.5)
                .overlay(Circle().stroke(Color.chartLine, lineWidth: 1.7))
        }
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
                Text("\(label): \(mean)").font(Typeface.callout)
            }
            ForEach(week.notes, id: \.self) { Text($0).font(Typeface.callout) }
            if week.activityCount > 0 {
                Button("View activities (\(week.activityCount))", action: viewActivities)
                    .buttonStyle(.quiet)
            }
        }
        .card()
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
        BlurStack(spacing: 0) {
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
        .scrollBlur(.handledInside)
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
