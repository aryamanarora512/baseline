import Charts
import SwiftUI

/// The first question on Progress: am I moving toward my goals? One measure per goal,
/// with a plain verdict, from recorded training only. Every chart below still follows.
struct GoalProgressSection: View {
    @Environment(Session.self) private var session
    /// Opens that sport's full analysis further down the page.
    var openSport: (SportView) -> Void = { _ in }
    @State private var state: GoalProgressState?

    var body: some View {
        // A VStack rather than a Group: an empty Group is no view at all, and its task would never run.
        VStack(alignment: .leading, spacing: Spacing.l) {
            if let state, state.status == "ready" {
                if let block = state.block { BlockMoons(block: block) }
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(state.goals) { goal in
                        GoalRow(goal: goal) { SportView(rawValue: goal.sport).map(openSport) }
                            .padding(.vertical, Spacing.l)
                            .overlay(alignment: .top) { Rectangle().fill(.hairline).frame(height: 1) }
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .task(id: session.dataVersion) { state = try? await session.goalProgress() }
    }
}

/// The training block as a row of moons, one a week, each filling as sessions get done.
struct BlockMoons: View {
    let block: TrainingBlock

    var body: some View {
        HStack(spacing: Spacing.m) {
            HStack(spacing: Spacing.s) {
                ForEach(block.weeks) { week in
                    Moon(phase: week.phase, size: week.current ? 26 : 18)
                        .frame(width: 30, height: 30)
                }
            }
            Spacer(minLength: 0)
            Text("Week \(block.week) of \(block.of)").font(Typeface.caption)
                .padding(.horizontal, Spacing.m)
                .frame(height: 30)
                .background(Color.white.opacity(0.1), in: .capsule)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Week \(block.week) of \(block.of). \(block.done) of \(block.planned) sessions done this block.")
    }
}

private struct GoalRow: View {
    let goal: GoalProgressState.Goal
    let open: () -> Void
    @State private var selected: String?

    private var color: Color { SportColor.of(goal.sport) }
    private var plotted: [GoalProgressState.Point] { goal.points.filter { $0.trend != nil } }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Button(action: open) {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    HStack(alignment: .firstTextBaseline) {
                        Text(goal.roleLabel).font(Typeface.caption).tracking(1.2).foregroundStyle(.inkMuted)
                        Spacer(minLength: Spacing.s)
                        Text(goal.change ?? goal.verdictLabel)
                            .font(goal.change == nil ? Typeface.callout : Typeface.title2)
                            .foregroundStyle(verdictColor).monospacedDigit()
                    }
                    Text(goal.title).font(Typeface.headline)
                    if let value = reading.value {
                        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                            Text(value).font(Typeface.figure).monospacedDigit().contentTransition(.numericText())
                            Text(reading.caption).font(Typeface.callout).foregroundStyle(.inkMuted)
                        }
                    } else {
                        Text(goal.caption).font(Typeface.callout).foregroundStyle(.inkMuted)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint("Shows this sport's full analysis below")

            if plotted.count >= 2 {
                curve.frame(height: 88).padding(.top, Spacing.xs)
                Rectangle().fill(Color.white.opacity(0.3)).frame(height: 1)
                HStack(alignment: .firstTextBaseline) {
                    Text(plotted.first.map { DateText.short($0.week) } ?? "").frame(maxWidth: .infinity, alignment: .leading)
                    Text(goal.change == nil ? "" : goal.verdictLabel + (goal.lowerIsBetter ? ", higher is faster" : ""))
                    Text(plotted.last.map { DateText.short($0.week) } ?? "").frame(maxWidth: .infinity, alignment: .trailing)
                }
                .font(Typeface.caption).foregroundStyle(.inkMuted).lineLimit(1).minimumScaleFactor(0.8)
            }
        }
    }

    private var reading: (value: String?, caption: String) {
        if let selected, let point = goal.points.first(where: { $0.week == selected }), let display = point.display {
            return (display, DateText.readable(point.week))
        }
        return (goal.value, goal.caption)
    }

    /// Coloured for the sport when it's going the right way; plain otherwise.
    private var verdictColor: Color {
        switch goal.verdict {
        case "improving", "maintained": color
        default: Color.inkMuted
        }
    }

    private var yDomain: [Double] {
        let values = plotted.compactMap(\.trend)
        let low = values.min() ?? 0, high = values.max() ?? 1
        let pad = max((high - low) * 0.18, abs(high) * 0.01)
        // Pace reads better flipped, so up always means better.
        return goal.lowerIsBetter ? [high + pad, low - pad] : [low - pad, high + pad]
    }

    private var curve: some View {
        Chart {
            ForEach(plotted) { point in
                if let day = point.day, let trend = point.trend {
                    LineMark(x: .value("Week", day), y: .value("Value", trend))
                        .interpolationMethod(.catmullRom)
                        .foregroundStyle(color)
                        .lineStyle(StrokeStyle(lineWidth: 2.4, lineCap: .round))
                }
            }
            if let selected, let point = goal.points.first(where: { $0.week == selected }), let day = point.day {
                RuleMark(x: .value("Week", day)).foregroundStyle(Color.white.opacity(0.3))
            }
            if let last = plotted.last, let day = last.day, let trend = last.trend {
                PointMark(x: .value("Week", day), y: .value("Value", trend)).foregroundStyle(color).symbolSize(44)
            }
        }
        .chartYScale(domain: yDomain)
        .chartYAxis(.hidden)
        .chartXAxis(.hidden)
        .chartPlotStyle { $0.padding(.horizontal, 4) }
        .chartOverlay { proxy in
            GeometryReader { geometry in
                Color.clear.contentShape(.rect).onTapGesture { location in
                    guard let frame = proxy.plotFrame, let day: Date = proxy.value(atX: location.x - geometry[frame].minX) else { return }
                    let nearest = goal.points.filter { $0.value != nil }
                        .min { abs(($0.day ?? .distantPast).timeIntervalSince(day)) < abs(($1.day ?? .distantPast).timeIntervalSince(day)) }
                    selected = selected == nearest?.week ? nil : nearest?.week
                }
            }
        }
        .sensoryFeedback(.selection, trigger: selected)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(goal.title)
        .accessibilityValue("\(goal.value ?? "No value yet"), \(goal.verdictLabel)")
    }
}
