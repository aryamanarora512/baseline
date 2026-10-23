import Charts
import SwiftUI

/// Power and heart rate for one recorded activity: charts, zones, and metrics.
/// Embedded in the activity page and pushed from Analyze.
struct RideAnalysisSection: View {
    @Environment(Session.self) private var session
    let activityID: Int
    @State private var analysis: RideAnalysis?
    @State private var problem: String?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            if let analysis {
                if analysis.available {
                    AnalysisContent(analysis: analysis)
                } else {
                    Text(analysis.reason ?? "This activity can't be analysed.").foregroundStyle(.inkMuted)
                }
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView("Analysing").frame(maxWidth: .infinity, minHeight: 160)
            }
        }
        .task(id: session.dataVersion) {
            do {
                analysis = try await session.analysis(activityID: activityID)
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }
}

/// A pushed page showing one ride's analysis.
struct RideAnalysisScreen: View {
    let activity: Activity

    var body: some View {
        Page {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(activity.name).font(Typeface.title2)
                Text(activity.startedAt.formatted(Date.FormatStyle(date: .complete, time: .shortened)))
                    .font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            RideAnalysisSection(activityID: activity.id)
        }
        .navigationTitle("Ride analysis")
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct AnalysisContent: View {
    let analysis: RideAnalysis
    @State private var selected: Double?

    var body: some View {
        if let classification = analysis.classification {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Eyebrow("Power and heart rate")
                Text(classification.label).font(Typeface.title2)
                Text(classification.basis == "none" ? "Intensity unknown: \(classification.detail)."
                     : "From \(classification.basis): \(classification.detail).")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
        }

        if let series = analysis.series, !series.t.isEmpty {
            StreamCharts(series: series, ftp: analysis.ftp?.watts, thresholdHr: analysis.thresholdHr, selected: $selected)
        }

        if let metrics = analysis.metrics, !metrics.isEmpty {
            LazyVGrid(columns: [GridItem(.flexible(), spacing: Spacing.m), GridItem(.flexible())], spacing: Spacing.m) {
                ForEach(metrics) { metric in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(metric.label).font(Typeface.caption).foregroundStyle(.inkMuted)
                        Text(metric.display).font(Typeface.title2).monospacedDigit()
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .card(padding: Spacing.m)
                    .accessibilityElement(children: .combine)
                    .accessibilityHint(metric.definition)
                }
            }
        }

        if let peaks = analysis.peaks, !peaks.isEmpty {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Best recorded power").font(Typeface.label)
                HStack {
                    ForEach(peaks, id: \.label) { peak in
                        VStack(spacing: 2) {
                            Text(peak.display).font(Typeface.headline).monospacedDigit()
                            Text(peak.label).font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                        .frame(maxWidth: .infinity)
                        .accessibilityElement(children: .combine)
                    }
                }
                Text("Highest average over each duration of continuous recording. A 20-minute best isn't the same as FTP.")
                    .font(Typeface.caption).foregroundStyle(.inkMuted)
            }
        }

        if let zones = analysis.powerZones {
            ZoneBars(title: "Time in power zones", subtitle: "Zones from your FTP of \(analysis.ftp?.watts ?? 0) W on this date.",
                     rows: zones, color: ZoneColor.power)
        }
        if let zones = analysis.hrZones {
            ZoneBars(title: "Time in heart-rate zones", subtitle: "Zones from your threshold heart rate of \(analysis.thresholdHr ?? 0) bpm.",
                     rows: zones, color: ZoneColor.heartRate)
        }

        if let decoupling = analysis.decoupling {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                HStack {
                    Text("Aerobic decoupling").font(Typeface.label)
                    Spacer()
                    Text(decoupling.display ?? "Not reported").monospacedDigit()
                }
                Text(decoupling.available ? (decoupling.explanation ?? "") : (decoupling.reason ?? ""))
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            .card(padding: Spacing.l)
        }

        if let limits = analysis.limits, !limits.isEmpty {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                ForEach(limits, id: \.self) { Text($0).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true) }
            }
        }

        if let metrics = analysis.metrics {
            DisclosureGroup("How these are calculated") {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    ForEach(metrics) { metric in
                        Text("\(Text(metric.label).bold()): \(metric.definition)")
                    }
                    Text("A pause longer than 5 seconds splits the ride; values are never bridged across it. Missing samples are never counted as zero.")
                    Text("Calculation \(analysis.calculationVersion ?? "")").foregroundStyle(.inkMuted)
                }
                .font(Typeface.callout)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, Spacing.s)
            }
            .font(Typeface.callout)
        }
    }
}

/// Power above, heart rate below, sharing one time axis and one selection.
private struct StreamCharts: View {
    let series: ChartSeries
    let ftp: Int?
    let thresholdHr: Int?
    @Binding var selected: Double?

    private struct Point: Identifiable {
        let minute: Double
        let value: Double
        let segment: Int
        var id: Double { minute }
    }

    private func points(_ values: [Double?]?) -> [Point] {
        guard let values else { return [] }
        return series.t.indices.compactMap { i in
            values[i].map { Point(minute: series.t[i] / 60, value: $0, segment: series.segment[i]) }
        }
    }

    private var readout: String? {
        guard let selected, let index = series.t.indices.min(by: { abs(series.t[$0] / 60 - selected) < abs(series.t[$1] / 60 - selected) }) else { return nil }
        let seconds = Int(series.t[index])
        var parts = [String(format: "%d:%02d", seconds / 3600, (seconds % 3600) / 60)]
        if let p = series.power?[index] { parts.append("\(Int(p.rounded())) W") }
        if let h = series.heartRate?[index] { parts.append("\(Int(h.rounded())) bpm") }
        if let c = series.cadence?[index] { parts.append("\(Int(c.rounded())) rpm") }
        return parts.joined(separator: " · ")
    }

    var body: some View {
        let power = points(series.power)
        let heart = points(series.heartRate)
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(readout ?? "Touch a chart to read values at a moment. Averaged over \(series.bucketS ?? 1)-second steps.")
                .font(Typeface.callout).monospacedDigit().foregroundStyle(readout == nil ? .inkMuted : .ink)
                .frame(minHeight: 22, alignment: .leading)
            if !power.isEmpty {
                chart(power, unit: "W", color: .chartLine, reference: ftp.map { (Double($0), "FTP") }, height: 150)
            }
            if !heart.isEmpty {
                chart(heart, unit: "bpm", color: ZoneColor.heartLine, reference: thresholdHr.map { (Double($0), "Threshold") }, height: 110)
            }
        }
    }

    private func chart(_ data: [Point], unit: String, color: Color, reference: (Double, String)?, height: CGFloat) -> some View {
        Chart {
            ForEach(data) { point in
                LineMark(x: .value("Minute", point.minute), y: .value(unit, point.value), series: .value("Segment", point.segment))
                    .foregroundStyle(color)
                    .lineStyle(StrokeStyle(lineWidth: 1.4))
                    .interpolationMethod(.linear)
            }
            if let reference {
                RuleMark(y: .value(reference.1, reference.0))
                    .foregroundStyle(Color.ink.opacity(0.5))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    .annotation(position: .top, alignment: .trailing, spacing: 2) {
                        Text(reference.1).font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
            }
            if let selected {
                RuleMark(x: .value("Selected", selected)).foregroundStyle(Color.ink.opacity(0.6)).lineStyle(StrokeStyle(lineWidth: 1))
            }
        }
        .chartXSelection(value: $selected)
        .chartYScale(domain: yDomain(data, reference: reference?.0, fromZero: unit == "W"))
        .chartXAxis {
            AxisMarks(values: .automatic(desiredCount: 5)) { value in
                AxisGridLine().foregroundStyle(Color.ink.opacity(0.1))
                AxisValueLabel {
                    if let minutes = value.as(Double.self) {
                        Text(String(format: "%d:%02d", Int(minutes) / 60, Int(minutes) % 60)).font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                AxisGridLine(stroke: StrokeStyle(lineWidth: 1, dash: [3, 3])).foregroundStyle(Color.ink.opacity(0.14))
                AxisValueLabel {
                    if let number = value.as(Double.self) {
                        Text("\(Int(number))").font(Typeface.caption).foregroundStyle(.inkMuted).monospacedDigit()
                    }
                }
            }
        }
        .frame(height: height)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(unit == "W" ? "Power over the ride" : "Heart rate over the ride")
        .accessibilityValue(summary(data, unit: unit))
    }

    /// Power starts at zero; heart rate fits its range (a zero baseline would flatten it).
    private func yDomain(_ data: [Point], reference: Double?, fromZero: Bool) -> ClosedRange<Double> {
        let values = data.map(\.value) + (reference.map { [$0] } ?? [])
        guard let low = values.min(), let high = values.max() else { return 0...1 }
        if fromZero { return 0...(high * 1.08) }
        return max(0, low - 10)...(high + 8)
    }

    private func summary(_ data: [Point], unit: String) -> String {
        guard let low = data.map(\.value).min(), let high = data.map(\.value).max() else { return "" }
        return "From \(Int(low)) to \(Int(high)) \(unit)"
    }
}

/// Labelled horizontal bars: zone, range, time, and share. Readable without colour.
struct ZoneBars: View {
    let title: String
    let subtitle: String
    let rows: [ZoneRow]
    let color: (Int) -> Color

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(title).font(Typeface.label)
            Text(subtitle).font(Typeface.caption).foregroundStyle(.inkMuted)
            ForEach(rows) { row in
                VStack(alignment: .leading, spacing: 3) {
                    HStack(alignment: .firstTextBaseline) {
                        Text("Z\(row.zone) \(row.label)").font(Typeface.callout)
                        Text(row.range).font(Typeface.caption).foregroundStyle(.inkMuted)
                        Spacer()
                        Text(row.display).font(Typeface.callout).monospacedDigit()
                        Text("\(Int((row.share * 100).rounded()))%").font(Typeface.caption).foregroundStyle(.inkMuted)
                            .monospacedDigit().frame(width: 38, alignment: .trailing)
                    }
                    GeometryReader { proxy in
                        ZStack(alignment: .leading) {
                            Capsule().fill(Color.white.opacity(0.08))
                            Capsule().fill(color(row.zone)).frame(width: max(row.share > 0 ? 3 : 0, proxy.size.width * row.share))
                        }
                    }
                    .frame(height: 6)
                }
                .accessibilityElement(children: .combine)
            }
        }
    }
}
