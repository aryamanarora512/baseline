import Charts
import SwiftUI

/// A titled section with a range menu, shared by the sport insights.
private struct InsightHeader: View {
    let title: String
    let ranges: [RangeChoice]
    let current: String
    let choose: (String) -> Void

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(Typeface.title2).accessibilityAddTraits(.isHeader)
            Spacer()
            Menu {
                ForEach(ranges) { option in
                    Button { choose(option.key) } label: {
                        if option.key == current { Label(option.label.capitalizedFirst, systemImage: "checkmark") }
                        else { Text(option.label.capitalizedFirst) }
                    }
                }
            } label: {
                HStack(spacing: Spacing.xs) {
                    Text(ranges.first { $0.key == current }?.label.capitalizedFirst ?? current)
                    Image(systemName: "chevron.down").font(.footnote.weight(.semibold))
                }
                .font(Typeface.callout)
                .foregroundStyle(Color.chartLine)
                .frame(minHeight: Metrics.touch)
            }
        }
    }
}

// MARK: - Cycling

/// The power curve: best average power for every duration, this period against
/// the previous one (or all-time records), with four fingerprint tiles.
struct PowerCurveSection: View {
    @Environment(Session.self) private var session
    @AppStorage("insights.powerCurve.range") private var range = "3m"
    @AppStorage("insights.powerCurve.compare") private var compare = "previous"
    @State private var curve: PowerCurve?
    @State private var problem: String?
    @State private var focus = 300

    private struct Key: Hashable { let range: String; let compare: String; let version: Int }
    private static let ticks = [1, 5, 60, 300, 1200, 3600, 14400]

    var body: some View {
        BlurStack(spacing: Spacing.m) {
            if let curve {
                InsightHeader(title: "Power curve", ranges: curve.ranges, current: curve.range) { range = $0 }
                    .scrollBlur(.uniform)
                if let sentence = curve.sentence {
                    Text(sentence).fixedSize(horizontal: false, vertical: true)
                }
                if curve.points.isEmpty {
                    Text("No rides with a power meter in the \(curve.rangeLabel). The curve fills in from any ride with power.")
                        .foregroundStyle(.inkMuted).card(padding: Spacing.l)
                } else {
                    chart(curve)
                    legend(curve).scrollBlur(.uniform)
                    fingerprint(curve)
                    focusDetail(curve)
                }
                Text(curve.definition).font(Typeface.caption).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 240)
            }
        }
        .task(id: Key(range: range, compare: compare, version: session.dataVersion)) {
            do {
                curve = try await session.powerCurve(range: range, compare: compare)
                problem = nil
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }

    private func chart(_ curve: PowerCurve) -> some View {
        let current = curve.points.compactMap { p in p.current.map { (p.seconds, Double($0.watts)) } }
        let comparison = curve.points.compactMap { p in p.comparison.map { (p.seconds, Double($0.watts)) } }
        let top = (current + comparison).map(\.1).max() ?? 100
        return Chart {
            ForEach(comparison, id: \.0) { seconds, watts in
                LineMark(x: .value("Duration", seconds), y: .value("Watts", watts), series: .value("Series", "comparison"))
                    .foregroundStyle(Color.ink.opacity(0.55))
                    .lineStyle(StrokeStyle(lineWidth: 1.4, dash: [5, 4]))
                    .interpolationMethod(.monotone)
            }
            ForEach(current, id: \.0) { seconds, watts in
                AreaMark(x: .value("Duration", seconds), y: .value("Watts", watts))
                    .foregroundStyle(LinearGradient(colors: [Color.chartLine.opacity(0.45), Color.chartLine.opacity(0.02)],
                                                    startPoint: .top, endPoint: .bottom))
                    .interpolationMethod(.monotone)
                LineMark(x: .value("Duration", seconds), y: .value("Watts", watts), series: .value("Series", "current"))
                    .foregroundStyle(Color.chartLine)
                    .lineStyle(StrokeStyle(lineWidth: 2, lineCap: .round))
                    .interpolationMethod(.monotone)
            }
            if let point = current.first(where: { $0.0 == focus }) {
                RuleMark(x: .value("Duration", point.0))
                    .foregroundStyle(Color.ink.opacity(0.5))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                PointMark(x: .value("Duration", point.0), y: .value("Watts", point.1))
                    .symbol { PointSymbol(selected: true) }
            }
        }
        .chartXScale(domain: 1...14400, type: .log)
        .chartYScale(domain: 0...(top * 1.1))
        .chartXAxis {
            AxisMarks(values: Self.ticks) { value in
                AxisGridLine().foregroundStyle(Color.ink.opacity(0.12))
                AxisValueLabel {
                    if let seconds = value.as(Int.self) {
                        Text(Self.tickLabel(seconds)).font(Typeface.axis).foregroundStyle(.ink)
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [3, 2.5])).foregroundStyle(Color.ink.opacity(0.18))
                AxisValueLabel {
                    if let watts = value.as(Double.self) { Text("\(Int(watts))").font(Typeface.axis).foregroundStyle(.ink) }
                }
            }
        }
        .frame(height: 220)
        .accessibilityLabel("Power curve: best power for each duration, \(curve.rangeLabel), compared with \(curve.comparisonLabel.lowercased())")
    }

    private static func tickLabel(_ seconds: Int) -> String {
        seconds < 60 ? "\(seconds)s" : seconds < 3600 ? "\(seconds / 60)m" : "\(seconds / 3600)h"
    }

    private func legend(_ curve: PowerCurve) -> some View {
        HStack(spacing: Spacing.l) {
            HStack(spacing: Spacing.s) {
                Capsule().fill(Color.chartLine).frame(width: 22, height: 2.5)
                Text(curve.rangeLabel.capitalizedFirst)
            }
            Menu {
                Button { compare = "previous" } label: { Text("Against the period before") }
                Button { compare = "records" } label: { Text("Against all-time records") }
            } label: {
                HStack(spacing: Spacing.s) {
                    Path { p in p.move(to: CGPoint(x: 0, y: 1)); p.addLine(to: CGPoint(x: 22, y: 1)) }
                        .stroke(Color.ink.opacity(0.55), style: StrokeStyle(lineWidth: 1.4, dash: [5, 4]))
                        .frame(width: 22, height: 2)
                    Text(curve.comparisonLabel)
                    Image(systemName: "chevron.up.chevron.down").font(.caption2)
                }
                .foregroundStyle(.ink)
            }
        }
        .font(Typeface.caption)
    }

    private func fingerprint(_ curve: PowerCurve) -> some View {
        LazyVGrid(columns: [GridItem(.flexible(), spacing: Spacing.s), GridItem(.flexible(), spacing: Spacing.s)],
                  spacing: Spacing.s) {
            ForEach(curve.fingerprint) { tile in
                Button { withAnimation(.snappy) { focus = tile.seconds } } label: {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Best \(tile.label)").font(Typeface.caption).foregroundStyle(.inkMuted)
                        Text(tile.current.map { "\($0.watts) W" } ?? "—").font(Typeface.title2).monospacedDigit()
                        Text(change(tile)).font(Typeface.caption).foregroundStyle(tile.status == "up" ? SportColor.of("running") : .inkMuted)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(Spacing.m)
                    .background(tile.seconds == focus ? Color.surfaceRaised : Color.surface, in: .rect(cornerRadius: 8))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(tile.seconds == focus ? Color.chartLine : Color.clear, lineWidth: 1))
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(tile.seconds == focus ? .isSelected : [])
            }
        }
        .scrollBlur(.uniform)
    }

    private func change(_ tile: PowerCurve.Tile) -> String {
        switch tile.status {
        case "up": "↑ \(tile.changePercent.map { "\(abs($0).formatted(.number.precision(.fractionLength(0))))%" } ?? "")"
        case "down": "↓ \(tile.changePercent.map { "\(abs($0).formatted(.number.precision(.fractionLength(0))))%" } ?? "")"
        case "same": "≈ same"
        case "new": "No comparison"
        default: "No ride"
        }
    }

    @ViewBuilder
    private func focusDetail(_ curve: PowerCurve) -> some View {
        if let tile = curve.fingerprint.first(where: { $0.seconds == focus }), let effort = tile.current {
            NavigationLink(value: effort.activityId) {
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Best \(tile.label): \(effort.watts) W").font(Typeface.headline)
                        Text("\(effort.name), \(effort.label)" + (tile.comparison.map { " · was \($0.watts) W on \($0.label)" } ?? ""))
                            .font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                    Spacer()
                    Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint("Opens the ride")
        }
    }
}

// MARK: - Running

/// Pace against heart rate, one point per run. Further right is faster.
struct RunningExplorerSection: View {
    @Environment(Session.self) private var session
    @AppStorage("insights.running.range") private var range = "6m"
    @State private var explorer: RunningExplorer?
    @State private var problem: String?
    @State private var selected: Int?
    @State private var touched: Double?

    private struct Key: Hashable { let range: String; let version: Int }

    var body: some View {
        BlurStack(spacing: Spacing.m) {
            if let explorer {
                InsightHeader(title: "Pace and heart rate", ranges: explorer.ranges, current: explorer.range) { range = $0 }
                    .scrollBlur(.uniform)
                if let comparison = explorer.comparison {
                    Text(comparison.sentence).fixedSize(horizontal: false, vertical: true)
                }
                if explorer.points.isEmpty {
                    Text("No runs with heart rate in the \(explorer.rangeLabel). Import a run recorded with a heart-rate strap or watch.")
                        .foregroundStyle(.inkMuted).card(padding: Spacing.l)
                } else {
                    chart(explorer)
                    HStack(spacing: Spacing.l) {
                        HStack(spacing: Spacing.xs) {
                            Circle().fill(Color.chartLine.opacity(0.25)).frame(width: 8, height: 8)
                            Text("Older")
                            Image(systemName: "arrow.right").font(.caption2)
                            Circle().fill(Color.chartLine).frame(width: 8, height: 8)
                            Text("Newer")
                        }
                        Spacer()
                        Text("Faster →").foregroundStyle(.inkMuted)
                    }
                    .font(Typeface.caption)
                    if let point = explorer.points.first(where: { $0.activityId == selected }) {
                        NavigationLink(value: point.activityId) {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("\(point.paceDisplay) at \(point.heartRate) bpm").font(Typeface.headline)
                                    Text("\(point.name), \(point.label) · \(point.distanceDisplay)"
                                         + (point.elapsedPaceDisplay.map { " · \($0) including stops" } ?? ""))
                                        .font(Typeface.caption).foregroundStyle(.inkMuted)
                                }
                                Spacer()
                                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
                            }
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                    }
                }
                if let reason = explorer.leftOutReason {
                    Text("\(explorer.leftOut) run\(explorer.leftOut == 1 ? "" : "s") left out. \(reason)")
                        .font(Typeface.caption).foregroundStyle(.inkMuted)
                }
                Text(explorer.definition).font(Typeface.caption).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 240)
            }
        }
        .task(id: Key(range: range, version: session.dataVersion)) {
            do {
                explorer = try await session.runningExplorer(range: range)
                problem = nil
                if selected == nil { selected = explorer?.points.last?.activityId }
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }

    private func chart(_ explorer: RunningExplorer) -> some View {
        // Pace runs right to left as it gets faster, so it's plotted negated.
        let paces = explorer.points.map(\.pace)
        let rates = explorer.points.map { Double($0.heartRate) }
        let band = explorer.comparison?.band.split(separator: "–").compactMap { Double($0.prefix(3)) }
        return Chart {
            if let band, band.count == 2 {
                RectangleMark(yStart: .value("Band", band[0]), yEnd: .value("Band", band[1] + 1))
                    .foregroundStyle(Color.white.opacity(0.06))
            }
            ForEach(explorer.points) { point in
                PointMark(x: .value("Pace", -point.pace), y: .value("Heart rate", point.heartRate))
                    .foregroundStyle(Color.chartLine.opacity(0.22 + 0.78 * point.recency))
                    .symbolSize(point.activityId == selected ? 140 : 46)
                    .accessibilityLabel(point.label)
                    .accessibilityValue("\(point.paceDisplay), \(point.heartRate) beats per minute")
            }
        }
        .chartXScale(domain: -((paces.max() ?? 400) + 10)...(-((paces.min() ?? 300) - 10)))
        .chartYScale(domain: ((rates.min() ?? 120) - 4)...((rates.max() ?? 170) + 4))
        .chartXSelection(value: $touched)
        .onChange(of: touched) { _, value in
            guard let value else { return }
            selected = explorer.points.min { abs(-$0.pace - value) < abs(-$1.pace - value) }?.activityId
        }
        .chartXAxis {
            AxisMarks(values: .automatic(desiredCount: 4)) { value in
                AxisGridLine().foregroundStyle(Color.ink.opacity(0.12))
                AxisValueLabel {
                    if let negative = value.as(Double.self) {
                        let pace = Int(-negative)
                        Text(String(format: "%d:%02d", pace / 60, pace % 60)).font(Typeface.axis).foregroundStyle(.ink)
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [3, 2.5])).foregroundStyle(Color.ink.opacity(0.18))
                AxisValueLabel { if let bpm = value.as(Double.self) { Text("\(Int(bpm))").font(Typeface.axis).foregroundStyle(.ink) } }
            }
        }
        .frame(height: 230)
        .sensoryFeedback(.selection, trigger: selected)
        .accessibilityLabel("Runs by pace and average heart rate, \(explorer.rangeLabel)")
    }
}

// MARK: - Triathlon

/// Weekly swim, bike, and run time stacked, the overall split, and brick workouts.
struct TriathlonBalanceSection: View {
    @Environment(Session.self) private var session
    @AppStorage("insights.triathlon.range") private var range = "12w"
    @State private var balance: TriathlonBalance?
    @State private var problem: String?

    private struct Key: Hashable { let range: String; let version: Int }
    private static let order = ["swimming", "cycling", "running"]

    var body: some View {
        BlurStack(spacing: Spacing.m) {
            if let balance {
                InsightHeader(title: "Discipline balance", ranges: balance.ranges, current: balance.range) { range = $0 }
                    .scrollBlur(.uniform)
                shareBar(balance)
                chart(balance)
                Eyebrow("Brick workouts").padding(.top, Spacing.s)
                if balance.bricks.isEmpty {
                    Text("No ride followed straight by a run in this range.").font(Typeface.callout).foregroundStyle(.inkMuted)
                }
                ForEach(balance.bricks.prefix(6)) { brick in brickRow(brick) }
                Text(balance.definition).font(Typeface.caption).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 240)
            }
        }
        .task(id: Key(range: range, version: session.dataVersion)) {
            do {
                balance = try await session.triathlonBalance(range: range)
                problem = nil
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }

    private func shareBar(_ balance: TriathlonBalance) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            GeometryReader { geometry in
                HStack(spacing: 2) {
                    ForEach(balance.shares.filter { $0.share > 0 }) { share in
                        Rectangle().fill(SportColor.of(share.sport))
                            .frame(width: max(2, (geometry.size.width - 4) * share.share))
                    }
                }
                .clipShape(.rect(cornerRadius: 5))
            }
            .frame(height: 12)
            HStack(spacing: Spacing.l) {
                ForEach(balance.shares) { share in
                    VStack(alignment: .leading, spacing: 0) {
                        Text("\(share.label) \(Int((share.share * 100).rounded()))%").font(Typeface.label)
                            .foregroundStyle(SportColor.of(share.sport))
                        Text(share.hoursDisplay).font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                }
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func chart(_ balance: TriathlonBalance) -> some View {
        Chart {
            ForEach(balance.weeks) { week in
                ForEach(Self.order, id: \.self) { sport in
                    BarMark(x: .value("Week", week.label), y: .value("Hours", Double(week.minutes[sport] ?? 0) / 60))
                        .foregroundStyle(by: .value("Discipline", SportColor.label(sport)))
                        .opacity(week.inProgress ? 0.45 : 1)
                }
            }
        }
        .chartForegroundStyleScale(["Swim": SportColor.of("swimming"), "Ride": SportColor.of("cycling"), "Run": SportColor.of("running")])
        .chartLegend(.hidden)
        .chartXAxis {
            // Every few weeks, starting one in, so the first label isn't clipped at the edge.
            AxisMarks(values: balance.weeks.enumerated().filter { ($0.offset - 1) % max(1, balance.weeks.count / 4) == 0 && $0.offset > 0 }
                .map(\.element.label)) { _ in
                AxisValueLabel().font(Typeface.axis).foregroundStyle(Color.ink)
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [3, 2.5])).foregroundStyle(Color.ink.opacity(0.18))
                AxisValueLabel { if let hours = value.as(Double.self) { Text("\(hours.formatted(.number.precision(.fractionLength(0))))h").font(Typeface.axis).foregroundStyle(.ink) } }
            }
        }
        .frame(height: 200)
        .accessibilityLabel("Hours per week by discipline")
    }

    private func brickRow(_ brick: TriathlonBalance.Brick) -> some View {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text(brick.label).font(Typeface.label)
                    HStack(alignment: .top, spacing: Spacing.s) {
                        leg("Ride", sport: "cycling", lines: [brick.bike.duration, brick.bike.weightedPower.map { "\($0) W" },
                                                                brick.bike.heartRate.map { "\($0) bpm" }], activity: brick.rideActivityId)
                        VStack(spacing: 2) {
                            Image(systemName: "arrow.right").font(.caption)
                            Text(brick.transition).font(Typeface.caption)
                        }
                        .foregroundStyle(.inkMuted)
                        .padding(.top, Spacing.m)
                        leg("Run", sport: "running", lines: [brick.run.duration, brick.run.pace, brick.run.heartRate.map { "\($0) bpm" }],
                            activity: brick.runActivityId)
                    }
                }
                .padding(.vertical, Spacing.xs)
    }

    private func leg(_ title: String, sport: String, lines: [String?], activity: Int) -> some View {
        NavigationLink(value: activity) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(Typeface.label).foregroundStyle(SportColor.of(sport))
                ForEach(lines.compactMap { $0 }, id: \.self) { Text($0).font(Typeface.caption).monospacedDigit() }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(Spacing.s)
            .background(Color.surface, in: .rect(cornerRadius: 6))
        }
        .buttonStyle(.plain)
    }
}
