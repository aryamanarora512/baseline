import Charts
import SwiftUI

/// One value on a date: a session of an exercise, or a ride's marker.
struct DatedPoint: Identifiable {
    let id: Int
    let day: Date
    let value: Double
    let display: String
    let label: String
}

/// A setting that applies from `start` until the next step, such as an FTP.
struct ReferenceStep {
    let start: Date
    let value: Double
}

/// One point per session on a real date axis, so the spacing between points is
/// the real time between them. Straight segments only; anything without a value
/// is left out rather than drawn as zero. An optional reference (a setting over
/// time) is drawn as a dashed step line, so the two can be compared.
struct DatedLineChart: View {
    let points: [DatedPoint]
    let unit: String
    /// Weights have no meaningful zero on this scale; counts and volumes start at 0 or above.
    var allowsNegativeFloor = true
    var reference: [ReferenceStep] = []
    @Binding var selected: Int?
    @State private var touched: Date?

    private static let axisDate: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "MMM d"
        return formatter
    }()

    private var xDomain: ClosedRange<Date> {
        guard let first = points.first?.day, let last = points.last?.day else { return Date()...Date() }
        let span = max(last.timeIntervalSince(first), 14 * 86_400)
        // Room on each side so a date label under the first or last point isn't cut off.
        let margin = max(span * 0.08, 4 * 86_400)
        return first.addingTimeInterval(-margin)...last.addingTimeInterval(margin)
    }

    /// The reference clipped to the visible dates: the value in effect at the left
    /// edge, every change inside, and the last value carried to the right edge.
    private var referenceLine: [(day: Date, value: Double)] {
        let domain = xDomain
        let sorted = reference.sorted { $0.start < $1.start }
        guard !sorted.isEmpty else { return [] }
        var line: [(day: Date, value: Double)] = []
        if let before = sorted.last(where: { $0.start <= domain.lowerBound }) {
            line.append((domain.lowerBound, before.value))
        }
        for step in sorted where step.start > domain.lowerBound && step.start < domain.upperBound {
            line.append((step.start, step.value))
        }
        if let last = line.last { line.append((domain.upperBound, last.value)) }
        return line
    }

    private var yDomain: ClosedRange<Double> {
        let values = points.map(\.value) + referenceLine.map(\.value)
        guard let low = values.min(), let high = values.max() else { return 0...1 }
        let pad = max((high - low) * 0.25, max(abs(high) * 0.04, 1))
        let floor = allowsNegativeFloor ? low - pad : max(0, low - pad)
        return floor...(high + pad * 2.2)  // room above for the selected value's label
    }

    var body: some View {
        Chart {
            ForEach(Array(referenceLine.enumerated()), id: \.offset) { _, step in
                LineMark(x: .value("Date", step.day), y: .value(unit, step.value), series: .value("Series", "reference"))
                    .interpolationMethod(.stepEnd)
                    .foregroundStyle(Color.ink.opacity(0.6))
                    .lineStyle(StrokeStyle(lineWidth: 1.4, dash: [5, 4]))
                    .accessibilityHidden(true)
            }
            ForEach(points) { point in
                LineMark(x: .value("Date", point.day), y: .value(unit, point.value), series: .value("Series", "values"))
                    .interpolationMethod(.linear)
                    .foregroundStyle(Color.chartLine)
                    .lineStyle(StrokeStyle(lineWidth: 1.8, lineCap: .round, lineJoin: .round))
                    .accessibilityHidden(true)
            }
            if let current = points.first(where: { $0.id == selected }) {
                RuleMark(x: .value("Date", current.day), yStart: .value("From", yDomain.lowerBound), yEnd: .value("To", current.value))
                    .foregroundStyle(Color.ink.opacity(0.75))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    .accessibilityHidden(true)
            }
            ForEach(points) { point in
                let isSelected = point.id == selected
                PointMark(x: .value("Date", point.day), y: .value(unit, point.value))
                    .symbol { PointSymbol(selected: isSelected) }
                    .annotation(position: .top, spacing: 6, overflowResolution: .init(x: .fit(to: .chart), y: .disabled)) {
                        if isSelected {
                            Text(point.display).font(Typeface.callout).foregroundStyle(.ink).monospacedDigit()
                        }
                    }
                    .accessibilityLabel(point.label)
                    .accessibilityValue(point.display)
            }
        }
        .chartXScale(domain: xDomain)
        .chartYScale(domain: yDomain)
        .chartXSelection(value: $touched)
        .onChange(of: touched) { _, date in
            guard let date else { return }
            selected = points.min { abs($0.day.timeIntervalSince(date)) < abs($1.day.timeIntervalSince(date)) }?.id
        }
        .chartXAxis {
            AxisMarks(values: .automatic(desiredCount: 4)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1)).foregroundStyle(Color.ink.opacity(0.16))
                AxisValueLabel {
                    if let date = value.as(Date.self) {
                        // Same "Oct 23" style as every date the server formats.
                        Text(Self.axisDate.string(from: date)).font(Typeface.axis).foregroundStyle(.ink).fixedSize()
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [3, 2.5])).foregroundStyle(Color.ink.opacity(0.22))
                AxisValueLabel {
                    if let number = value.as(Double.self) {
                        Text(number.formatted(.number.precision(.fractionLength(0)))).font(Typeface.axis).foregroundStyle(.ink)
                    }
                }
            }
        }
        .chartBackground { proxy in
            LineGlow(proxy: proxy, runs: [points.map { (x: $0.day, y: $0.value) }])
        }
        .frame(height: 220)
        .sensoryFeedback(.selection, trigger: selected)
    }
}
