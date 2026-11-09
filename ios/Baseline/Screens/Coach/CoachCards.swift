import Charts
import SwiftUI

// The cards a coach reply can carry under its words: how they're doing, a workout, and a
// short routine. Each draws only what the server sent, which comes from recorded training,
// the plan, or the session library.

/// "How am I doing?": the block so far, time by sport each week, and each goal's trend.
struct CoachReportCard: View {
    let report: CoachReport

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            if let block = report.block { blockRow(block) }
            if !report.volume.entries.isEmpty { volume }
            if !report.goals.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(report.goals) { goal in
                        CoachGoalRow(goal: goal)
                        Rule()
                    }
                }
            }
        }
        .padding(Spacing.l)
        .background(Color.surface, in: .rect(cornerRadius: Metrics.cardRadius))
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func blockRow(_ block: CoachReport.Block) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Eyebrow("Week \(block.week) of \(block.of)")
            HStack(spacing: Spacing.xs) {
                ForEach(block.weeks) { week in
                    let share = week.planned > 0 ? Double(week.done) / Double(week.planned) : 0
                    GeometryReader { proxy in
                        ZStack(alignment: .leading) {
                            Capsule().fill(week.current ? Color.ruleStrong : Color.rule)
                            Capsule().fill(Color.ink).frame(width: max(0, proxy.size.width * share))
                        }
                    }
                    .frame(height: 6)
                    .accessibilityElement()
                    .accessibilityLabel("Week \(week.number)\(week.recovery ? ", lighter" : ""): \(week.done) of \(week.planned) sessions done")
                }
            }
        }
    }

    private var volume: some View {
        let sports = report.volume.sports
        return VStack(alignment: .leading, spacing: Spacing.s) {
            HStack(alignment: .firstTextBaseline) {
                Eyebrow("Hours a week")
                Spacer()
                if let average = report.volume.averageLabel {
                    Text("avg \(average)").font(Typeface.caption).foregroundStyle(.inkMuted)
                }
            }
            Chart(report.volume.entries) { entry in
                BarMark(x: .value("Week", entry.label), y: .value("Hours", Double(entry.minutes) / 60))
                    .foregroundStyle(by: .value("Sport", SportColor.label(entry.sport)))
                    .cornerRadius(2)
            }
            .chartForegroundStyleScale(domain: sports.map(SportColor.label), range: sports.map(SportColor.of))
            .chartLegend(position: .bottom, alignment: .leading, spacing: Spacing.s)
            .chartXAxis {
                AxisMarks { _ in AxisValueLabel().font(Typeface.axis).foregroundStyle(Color.inkFaint) }
            }
            .chartYAxis {
                AxisMarks(position: .leading, values: .automatic(desiredCount: 3)) { _ in
                    AxisGridLine().foregroundStyle(Color.rule)
                    AxisValueLabel().font(Typeface.axis).foregroundStyle(Color.inkFaint)
                }
            }
            .frame(height: 150)
            .accessibilityLabel("Hours trained each week, by sport")
            if report.volume.untimedSessions > 0 {
                Text("Lifts without a recorded time count as sessions, not hours.")
                    .font(Typeface.caption).foregroundStyle(.inkFaint)
            }
        }
    }
}

/// One goal: its measure, where it is, and which way it's going.
private struct CoachGoalRow: View {
    let goal: CoachReport.Goal

    private var color: Color {
        switch goal.verdict {
        case "improving", "maintained": SportColor.of(goal.sport)
        default: Color.inkMuted
        }
    }

    var body: some View {
        HStack(alignment: .center, spacing: Spacing.m) {
            VStack(alignment: .leading, spacing: 3) {
                Text(goal.label.uppercased()).font(Typeface.caption).tracking(1).foregroundStyle(.inkFaint)
                Text(goal.measure.replacingOccurrences(of: " · ", with: ", ")).font(Typeface.callout).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    Text(goal.value ?? "—").font(Typeface.title2).monospacedDigit()
                    Text(goal.change.map { "\($0) · \(goal.verdictLabel)" } ?? goal.verdictLabel)
                        .font(Typeface.caption).foregroundStyle(color)
                }
            }
            Spacer(minLength: Spacing.s)
            if goal.points.count > 1 { sparkline }
        }
        .padding(.vertical, Spacing.m)
        .accessibilityElement(children: .combine)
    }

    private var sparkline: some View {
        let values = goal.points.map(\.value)
        let low = values.min() ?? 0, high = values.max() ?? 1
        let pad = max((high - low) * 0.15, abs(high) * 0.01)
        return Chart {
            ForEach(Array(goal.points.enumerated()), id: \.offset) { index, point in
                LineMark(x: .value("Week", index), y: .value("Value", point.value))
                    .interpolationMethod(.catmullRom)
                    .foregroundStyle(color)
                    .lineStyle(StrokeStyle(lineWidth: 2, lineCap: .round))
            }
            if let last = goal.points.last {
                PointMark(x: .value("Week", goal.points.count - 1), y: .value("Value", last.value))
                    .foregroundStyle(color).symbolSize(28)
            }
        }
        .chartXAxis(.hidden)
        .chartYAxis(.hidden)
        .chartYScale(domain: goal.lowerIsBetter ? [high + pad, low - pad] : [low - pad, high + pad])
        .frame(width: 104, height: 40)
        .accessibilityHidden(true)
    }
}

/// One session to look at: its shape, each block, and the one thing to aim for.
struct CoachWorkoutCard: View {
    let session: PlanSession

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            PlanSessionSummary(session: session, shapeHeight: 72)
            if !session.segments.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    Rule()
                    ForEach(Array(PlanSegment.grouped(session.segments).enumerated()), id: \.offset) { _, block in
                        HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(block.count > 1 ? "\(block.count) × \(block.segment.label)" : block.segment.label).font(Typeface.callout)
                                Text(block.segment.target ?? block.segment.cue).font(Typeface.caption).foregroundStyle(.inkMuted)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            Spacer(minLength: Spacing.s)
                            Text("\(block.segment.minutes) min").font(Typeface.caption).foregroundStyle(.inkMuted).monospacedDigit()
                        }
                        .padding(.vertical, Spacing.s)
                        .accessibilityElement(children: .combine)
                        Rule()
                    }
                }
            }
        }
        .padding(Spacing.l)
        .background(Color.surface, in: .rect(cornerRadius: Metrics.cardRadius))
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A short routine, step by step.
struct CoachRoutineCard: View {
    let routine: CoachRoutine

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            HStack(alignment: .firstTextBaseline) {
                Text(routine.title).font(Typeface.title2).accessibilityAddTraits(.isHeader)
                Spacer()
                Text("\(routine.minutes) min").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            ForEach(Array(routine.steps.enumerated()), id: \.offset) { index, step in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                    Text("\(index + 1)").font(Typeface.label).foregroundStyle(.ice).frame(width: 18, alignment: .leading)
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(step.label).font(Typeface.headline)
                            Spacer()
                            Text("\(step.minutes) min").font(Typeface.caption).foregroundStyle(.inkMuted).monospacedDigit()
                        }
                        Text(step.detail).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .accessibilityElement(children: .combine)
            }
            Text(routine.note).font(Typeface.caption).foregroundStyle(.inkFaint).fixedSize(horizontal: false, vertical: true)
        }
        .padding(Spacing.l)
        .background(Color.surface, in: .rect(cornerRadius: Metrics.cardRadius))
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
