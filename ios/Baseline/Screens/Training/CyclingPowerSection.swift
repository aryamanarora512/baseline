import Charts
import SwiftUI

/// Colours for the power chart's three lines. Colour is never the only cue: each
/// line has a labelled toggle above the chart.
private enum PowerLine {
    static func color(_ key: String) -> Color {
        switch key {
        case "zone2": Color(hex: 0x62D2E8)  // cool: easy riding
        case "zone3": Color.chartLine       // warm: hard riding
        default: Color(hex: 0xB79CF0)       // weighted power, behind the others
        }
    }
}

/// Cycling power over the weeks: smooth curves of average power at zone 2 and zone 3+
/// heart rate, with weighted power behind them. Tap a toggle to hide or show a line,
/// tap the chart to read a week's actual numbers. Below: the FTP estimate, the zone 2
/// target, and tips. Every number comes from the server.
struct CyclingPowerSection: View {
    @Environment(Session.self) private var session
    @AppStorage("insights.cyclingPower.range") private var range = "6m"
    @AppStorage("insights.cyclingPower.hidden") private var hiddenList = ""
    @State private var trend: PowerTrend?
    @State private var problem: String?
    @State private var selectedWeek: String?

    private struct Key: Hashable { let range: String; let version: Int }

    private var hidden: Set<String> { Set(hiddenList.split(separator: ",").map(String.init)) }

    var body: some View {
        BlurStack(spacing: Spacing.m) {
            if let trend {
                header(trend).scrollBlur(.uniform)
                toggles(trend)
                if let prompt = trend.prompt {
                    NavigationLink(value: PlanRoute.trainingZones) {
                        HStack(spacing: Spacing.s) {
                            Text(prompt).font(Typeface.callout).fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 0)
                            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
                        }
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                }
                chartPanel(trend)
                if let week = trend.weeks.first(where: { $0.start == selectedWeek }) {
                    selectedWeekRow(week)
                }
                targets(trend)
                tips(trend)
                explanation(trend)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 240).scrollBlur(.uniform)
            }
        }
        .task(id: Key(range: range, version: session.dataVersion)) {
            do {
                trend = try await session.powerTrend(range: range)
                problem = nil
                if let selected = selectedWeek, trend?.weeks.contains(where: { $0.start == selected }) != true {
                    selectedWeek = nil
                }
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }

    private func header(_ trend: PowerTrend) -> some View {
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
    }

    // MARK: Toggles

    private func toggles(_ trend: PowerTrend) -> some View {
        HStack(alignment: .top, spacing: Spacing.s) {
            ForEach(trend.series) { series in
                let point = series.points.first { $0.start == selectedWeek }
                let isPinned = selectedWeek != nil
                LineToggle(
                    series: series,
                    isOn: !hidden.contains(series.key),
                    value: isPinned ? point?.display : series.latestDisplay,
                    caption: isPinned ? (point?.minutes.map { "\($0) min" } ?? "No value") : series.change
                ) { toggle(series.key) }
            }
        }
    }

    private func toggle(_ key: String) {
        var next = hidden
        if next.contains(key) { next.remove(key) } else { next.insert(key) }
        withAnimation(.snappy(duration: 0.28)) { hiddenList = next.sorted().joined(separator: ",") }
    }

    // MARK: Chart

    private func chartPanel(_ trend: PowerTrend) -> some View {
        let visible = trend.series.filter { !hidden.contains($0.key) && $0.available }
        return Group {
            if !trend.series.contains(where: \.available) {
                Text("No rides with a power meter in the \(trend.rangeLabel). The curves fill in from any ride with power.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted)
                    .frame(maxWidth: .infinity, minHeight: 120, alignment: .center)
                    .multilineTextAlignment(.center)
            } else if visible.isEmpty {
                Text("Tap a line above to show it.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted)
                    .frame(maxWidth: .infinity, minHeight: 230, alignment: .center)
            } else {
                PowerCurvesChart(trend: trend, visible: visible, selectedWeek: $selectedWeek)
            }
        }
        .padding(Spacing.m)
        .background(Color(hex: 0x1A2631).opacity(0.8), in: .rect(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(Color.white.opacity(0.08), lineWidth: 1))
    }

    private func selectedWeekRow(_ week: PowerTrend.Week) -> some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text("Week of \(week.period)" + (week.inProgress ? " (in progress)" : "")).font(Typeface.label)
                Spacer()
                Button("Show latest") { withAnimation(.snappy(duration: 0.2)) { selectedWeek = nil } }
                    .font(Typeface.caption).foregroundStyle(Color.action)
                    .frame(minHeight: 28)
            }
            if week.rides.isEmpty {
                Text("No rides with power this week; the curve bridges it.").font(Typeface.caption).foregroundStyle(.inkMuted)
            }
            ForEach(week.rides) { ride in
                NavigationLink(value: ride.activityId) {
                    HStack {
                        Text("\(ride.label) · \(ride.name)").font(Typeface.callout).lineLimit(1)
                        Spacer(minLength: Spacing.s)
                        Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.inkMuted)
                    }
                    .frame(minHeight: 28)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
            }
        }
    }

    // MARK: Below the chart

    private func targets(_ trend: PowerTrend) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            HStack(alignment: .top, spacing: Spacing.s) {
                NavigationLink(value: PlanRoute.trainingZones) {
                    TargetTile(
                        title: "FTP estimate",
                        value: trend.ftp.estimate.map { "\($0.value) W" } ?? "Not enough data",
                        caption: trend.ftp.comparison ?? "Open training zones",
                        showsChevron: true
                    )
                }
                .buttonStyle(.plain)
                .accessibilityHint("Opens training zones")
                TargetTile(
                    title: "Zone 2 target",
                    value: trend.zone2Target?.range ?? "Set your FTP",
                    caption: trend.zone2Target?.basis ?? "Then your target shows here",
                    showsChevron: false
                )
            }
            if let projection = trend.ftp.projection {
                Text(projection).font(Typeface.callout).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func tips(_ trend: PowerTrend) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Eyebrow("To improve")
            ForEach(trend.tips) { tip in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    Image(systemName: "arrow.up.right").font(.system(size: 11, weight: .semibold)).foregroundStyle(Color.action)
                        .accessibilityHidden(true)
                    Text(tip.text).font(Typeface.callout).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func explanation(_ trend: PowerTrend) -> some View {
        DisclosureGroup("How this is calculated") {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text(trend.definition)
                if let estimate = trend.ftp.estimate { Text("FTP estimate: \(estimate.explanation)") }
                Text("Calculation \(trend.calculationVersion)").foregroundStyle(.inkMuted)
            }
            .font(Typeface.callout)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.top, Spacing.s)
        }
        .font(Typeface.callout)
        .scrollBlur(.uniform)
    }
}

/// A line's show/hide button, like the coloured circle beside an expression in Desmos:
/// filled when the line is on, hollow when it's hidden.
private struct LineToggle: View {
    let series: PowerTrend.Series
    let isOn: Bool
    let value: String?
    let caption: String?
    let action: () -> Void

    var body: some View {
        let color = PowerLine.color(series.key)
        Button(action: action) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 5) {
                    ZStack {
                        Circle().stroke(color, lineWidth: 1.6)
                        if isOn { Circle().fill(color) }
                    }
                    .frame(width: 11, height: 11)
                    Text(series.label).font(Typeface.caption).lineLimit(1).minimumScaleFactor(0.75)
                }
                Text(value ?? "—").font(Typeface.title2).monospacedDigit().lineLimit(1).minimumScaleFactor(0.7)
                    .foregroundStyle(isOn ? Color.ink : Color.inkMuted)
                Text(caption ?? " ").font(.custom(Typeface.family, size: 11, relativeTo: .caption2)).foregroundStyle(.inkMuted)
                    .lineLimit(1).minimumScaleFactor(0.7)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, Spacing.s + 2)
            .padding(.vertical, Spacing.s)
            .background(isOn ? color.opacity(0.1) : Color.clear, in: .rect(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(isOn ? color.opacity(0.55) : Color.white.opacity(0.14), lineWidth: 1))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(!series.available)
        .opacity(series.available ? 1 : 0.55)
        .sensoryFeedback(.selection, trigger: isOn)
        .accessibilityLabel("\(series.label), \(value ?? "no value")")
        .accessibilityValue(isOn ? "Shown" : "Hidden")
        .accessibilityHint(series.reason ?? "Shows or hides this line")
    }
}

private struct TargetTile: View {
    let title: String
    let value: String
    let caption: String
    let showsChevron: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(title).font(Typeface.caption).foregroundStyle(.inkMuted)
                Spacer(minLength: 0)
                if showsChevron {
                    Image(systemName: "chevron.right").font(.caption2.weight(.semibold)).foregroundStyle(.inkMuted)
                }
            }
            Text(value).font(Typeface.title2).monospacedDigit().lineLimit(1).minimumScaleFactor(0.7)
            Text(caption).font(Typeface.caption).foregroundStyle(.inkMuted).lineLimit(2).minimumScaleFactor(0.85)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(Spacing.m)
        .background(.surface, in: .rect(cornerRadius: 10))
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// The curves. Weekly values, already smoothed on the server, are drawn through a
/// Catmull-Rom spline, so there are no dots or straight segments. A curve breaks
/// across a long gap rather than inventing what happened in it, and a week alone
/// between gaps draws as a short dash.
private struct PowerCurvesChart: View {
    let trend: PowerTrend
    let visible: [PowerTrend.Series]
    @Binding var selectedWeek: String?

    private struct Sample: Identifiable {
        let id: String
        let day: Date
        let value: Double
        let display: String?
        let run: Int
    }

    /// The curve's weeks, numbered into runs separated by gaps.
    private func samples(_ series: PowerTrend.Series) -> [Sample] {
        var run = 0
        var previousHadValue = false
        var out: [Sample] = []
        for point in series.points {
            if let trend = point.trend, let day = DateText.day(point.start) {
                out.append(Sample(id: "\(series.key)-\(point.start)", day: day, value: trend, display: point.display, run: run))
                previousHadValue = true
            } else {
                if previousHadValue { run += 1 }
                previousHadValue = false
            }
        }
        // A line needs two points, so a week on its own becomes a short dash.
        let counts = Dictionary(grouping: out, by: \.run).mapValues(\.count)
        return out.flatMap { sample -> [Sample] in
            guard counts[sample.run] == 1 else { return [sample] }
            let dashHalfWidth: TimeInterval = 3 * 86_400
            return [Sample(id: sample.id + "-a", day: sample.day.addingTimeInterval(-dashHalfWidth), value: sample.value, display: sample.display, run: sample.run),
                    Sample(id: sample.id + "-b", day: sample.day.addingTimeInterval(dashHalfWidth), value: sample.value, display: sample.display, run: sample.run)]
        }
    }

    private var weekDays: [(start: String, day: Date)] {
        trend.weeks.compactMap { week in DateText.day(week.start).map { (week.start, $0) } }
    }

    private var yDomain: ClosedRange<Double> {
        let values = visible.flatMap { samples($0).map(\.value) }
        guard let low = values.min(), let high = values.max() else { return 0...100 }
        let pad = max((high - low) * 0.18, 10)
        return (low - pad)...(high + pad)
    }

    private var xDomain: ClosedRange<Date> {
        guard let first = weekDays.first?.day, let last = weekDays.last?.day, first < last else { return Date()...Date() }
        return first...last
    }

    var body: some View {
        let floor = yDomain.lowerBound
        Chart {
            if let weighted = visible.first(where: { $0.key == "weighted" }) {
                wash(weighted, floor: floor)
                curve(weighted, width: 1.6, glow: 0)
            }
            if let zone2 = visible.first(where: { $0.key == "zone2" }) {
                curve(zone2, width: 2.4, glow: 7)
            }
            if let zone3 = visible.first(where: { $0.key == "zone3" }) {
                curve(zone3, width: 2.4, glow: 7)
            }
            if let selected = weekDays.first(where: { $0.start == selectedWeek }) {
                RuleMark(x: .value("Week", selected.day))
                    .foregroundStyle(Color.ink.opacity(0.65))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    .accessibilityHidden(true)
            }
        }
        .chartXScale(domain: xDomain)
        .chartYScale(domain: yDomain)
        .chartOverlay { proxy in
            // A plain tap, which works inside the page's scroll view: tap a week to read
            // it, tap it again to go back to the latest.
            GeometryReader { geometry in
                Color.clear.contentShape(.rect)
                    .onTapGesture { location in
                        guard let plot = proxy.plotFrame,
                              let date: Date = proxy.value(atX: location.x - geometry[plot].origin.x) else { return }
                        select(date)
                    }
                    .accessibilityHidden(true)
            }
        }
        .chartXAxis {
            AxisMarks(values: .stride(by: .month, count: trend.range == "1y" ? 2 : 1)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1)).foregroundStyle(Color.white.opacity(0.07))
                AxisValueLabel(anchor: .top) {
                    if let date = value.as(Date.self) {
                        Text(date, format: .dateTime.month(.abbreviated)).font(Typeface.axis).foregroundStyle(.inkMuted).fixedSize()
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [2, 4])).foregroundStyle(Color.white.opacity(0.12))
                AxisValueLabel {
                    if let watts = value.as(Double.self) {
                        Text("\(Int(watts))").font(Typeface.axis).foregroundStyle(.inkMuted).monospacedDigit()
                    }
                }
            }
        }
        .frame(height: 230)
        .sensoryFeedback(.selection, trigger: selectedWeek)
        .accessibilityLabel("Average power by week, watts")
    }

    private func select(_ date: Date) {
        let nearest = weekDays.min { abs($0.day.timeIntervalSince(date)) < abs($1.day.timeIntervalSince(date)) }?.start
        withAnimation(.snappy(duration: 0.2)) { selectedWeek = nearest == selectedWeek ? nil : nearest }
    }

    /// The soft wash under a line, fading out toward the bottom of the chart.
    @ChartContentBuilder
    private func wash(_ series: PowerTrend.Series, floor: Double) -> some ChartContent {
        let color = PowerLine.color(series.key)
        ForEach(samples(series)) { sample in
            AreaMark(x: .value("Week", sample.day), yStart: .value("Floor", floor), yEnd: .value("Power", sample.value),
                     series: .value("Line", "wash-\(sample.run)"))
                .interpolationMethod(.catmullRom)
                .foregroundStyle(LinearGradient(colors: [color.opacity(0.42), color.opacity(0.02)], startPoint: .top, endPoint: .bottom))
                .accessibilityHidden(true)
        }
    }

    /// A curve with an optional wide, faint stroke beneath it as a glow.
    @ChartContentBuilder
    private func curve(_ series: PowerTrend.Series, width: CGFloat, glow: CGFloat) -> some ChartContent {
        let color = PowerLine.color(series.key)
        let all = samples(series)
        if glow > 0 {
            ForEach(all) { sample in
                LineMark(x: .value("Week", sample.day), y: .value("Power", sample.value),
                         series: .value("Line", "glow-\(series.key)-\(sample.run)"))
                    .interpolationMethod(.catmullRom)
                    .foregroundStyle(color.opacity(0.2))
                    .lineStyle(StrokeStyle(lineWidth: width + glow, lineCap: .round, lineJoin: .round))
                    .accessibilityHidden(true)
            }
        }
        ForEach(all) { sample in
            LineMark(x: .value("Week", sample.day), y: .value("Power", sample.value),
                     series: .value("Line", "line-\(series.key)-\(sample.run)"))
                .interpolationMethod(.catmullRom)
                .foregroundStyle(color)
                .lineStyle(StrokeStyle(lineWidth: width, lineCap: .round, lineJoin: .round))
                .accessibilityLabel(series.label)
                .accessibilityValue(sample.display ?? "No value this week")
        }
    }
}
