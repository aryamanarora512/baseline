import Charts
import SwiftUI

/// A structured workout drawn as blocks: width is time, height is target power as
/// a percentage of FTP, colour is the training zone. Ramps are drawn as slopes.
struct WorkoutProfileChart: View {
    let steps: [WorkoutStep]
    var compact = false

    private var topPct: Double {
        let highest = steps.map { max($0.startPct, $0.endPct) }.max() ?? 100
        return max(150, (highest / 50).rounded(.up) * 50 + (compact ? 0 : 10))
    }

    var body: some View {
        Chart {
            ForEach(steps) { step in
                // Two points per step; the area between them and zero is the block.
                AreaMark(x: .value("Minute", step.startS / 60), yStart: .value("Zero", 0.0),
                         yEnd: .value("% FTP", step.startPct), series: .value("Step", step.startS))
                    .foregroundStyle(ZoneColor.power(step.zone))
                    .interpolationMethod(.linear)
                AreaMark(x: .value("Minute", (step.startS + step.seconds) / 60), yStart: .value("Zero", 0.0),
                         yEnd: .value("% FTP", step.endPct), series: .value("Step", step.startS))
                    .foregroundStyle(ZoneColor.power(step.zone))
                    .interpolationMethod(.linear)
            }
            if !compact {
                RuleMark(y: .value("FTP", 100))
                    .foregroundStyle(Color.ink.opacity(0.55))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    .annotation(position: .top, alignment: .trailing, spacing: 2) {
                        Text("FTP").font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
            }
        }
        .chartYScale(domain: 0...topPct)
        .chartXScale(domain: 0...(steps.last.map { ($0.startS + $0.seconds) / 60 } ?? 1))
        .chartXAxis {
            if compact {
                AxisMarks { _ in }
            } else {
                AxisMarks(values: .stride(by: (steps.last.map { ($0.startS + $0.seconds) / 60 } ?? 60) > 70 ? 15 : 10)) { value in
                    AxisGridLine().foregroundStyle(Color.ink.opacity(0.12))
                    AxisValueLabel {
                        if let minutes = value.as(Double.self) {
                            Text("\(Int(minutes)) min").font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                    }
                }
            }
        }
        .chartYAxis {
            if compact {
                AxisMarks { _ in }
            } else {
                AxisMarks(position: .trailing, values: .stride(by: 50)) { value in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [3, 3])).foregroundStyle(Color.ink.opacity(0.14))
                    AxisValueLabel {
                        if let pct = value.as(Double.self), pct > 0 {
                            Text("\(Int(pct))%").font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                    }
                }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Workout profile")
        .accessibilityValue(steps.map(\.description).joined(separator: ". "))
    }
}

/// The zone key under a workout chart, so colour isn't the only cue.
struct ZoneLegend: View {
    let zones: [Int]

    private static let names = [1: "Recovery", 2: "Endurance", 3: "Tempo", 4: "Threshold", 5: "VO2max", 6: "Anaerobic", 7: "Sprint"]

    var body: some View {
        FlowLayout(spacing: Spacing.m) {
            ForEach(zones, id: \.self) { zone in
                HStack(spacing: Spacing.xs) {
                    RoundedRectangle(cornerRadius: 2).fill(ZoneColor.power(zone)).frame(width: 12, height: 12)
                    Text("Z\(zone) \(Self.names[zone] ?? "")")
                }
            }
        }
        .font(Typeface.caption)
        .foregroundStyle(.inkMuted)
        .accessibilityElement(children: .combine)
    }
}
