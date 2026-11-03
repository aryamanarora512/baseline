import SwiftUI

enum ThresholdRoute: Hashable {
    case setting(ThresholdMetric)
    case heartRateZones
}

extension ThresholdMetric {
    var shortTitle: String {
        switch self {
        case .ftp: "FTP"
        case .thresholdHr: "Threshold heart rate"
        case .maxHr: "Maximal heart rate"
        }
    }

    var explanation: String {
        switch self {
        case .ftp:
            "Functional threshold power: the highest power you can hold for about an hour. It sets your power zones, "
                + "each ride's intensity, and its training load."
        case .thresholdHr:
            "Lactate threshold heart rate: the heart rate you can hold for about an hour of hard effort. It sets your "
                + "heart-rate zones and classifies rides recorded without power."
        case .maxHr:
            "The highest heart rate you reach, usually only in an all-out finish. It's shown beside each heart-rate zone "
                + "as a share of your maximum. Baseline's ride analysis doesn't use it yet."
        }
    }

    var settingName: String {
        switch self {
        case .ftp: "Your FTP setting"
        case .thresholdHr: "Your threshold setting"
        case .maxHr: "Your maximum setting"
        }
    }
}

// MARK: - The list

/// Training zones: the settings Baseline's analysis is built on, each opening a
/// screen to change it and see how it's moving in your rides.
struct TrainingZonesView: View {
    @Environment(Session.self) private var session
    @State private var overview: ThresholdOverview?
    @State private var problem: String?

    var body: some View {
        Page {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Training zones").font(Typeface.display).accessibilityAddTraits(.isHeader)
                Text("The settings Baseline's analysis is built on. Open one to change it and see how it's moving in your rides.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            VStack(spacing: 0) {
                Rectangle().fill(Color.ink).frame(height: 2).accessibilityHidden(true)
                SettingRow(title: ThresholdMetric.ftp.title, value: overview.map { $0.ftp.map { "\($0.watts) W" } },
                           route: .setting(.ftp))
                SettingRow(title: ThresholdMetric.thresholdHr.title, value: overview.map { $0.thresholdHr.map { "\($0) bpm" } },
                           route: .setting(.thresholdHr))
                SettingRow(title: ThresholdMetric.maxHr.title, value: overview.map { $0.maxHr.map { "\($0) bpm" } },
                           route: .setting(.maxHr))
                SettingRow(title: "Heart rate zones", value: nil, route: .heartRateZones)
            }
            FormAlert(message: problem)
            Text("Baseline never changes these for you. It can suggest a value from your rides; you decide whether to use it.")
                .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        }
        .navigationTitle("")
        .navigationBarTitleDisplayMode(.inline)
        .navigationDestination(for: ThresholdRoute.self) { route in
            switch route {
            case .setting(let metric): ThresholdDetailView(metric: metric)
            case .heartRateZones: HeartRateZonesView()
            }
        }
        .task(id: session.dataVersion) {
            do {
                overview = try await session.thresholds()
                problem = nil
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }
}

/// One row of the list. `value` is nil for a row without a value box, and
/// `.some(nil)` while a setting isn't set.
private struct SettingRow: View {
    let title: String
    let value: String??
    let route: ThresholdRoute

    var body: some View {
        NavigationLink(value: route) {
            HStack(spacing: Spacing.m) {
                Text(title)
                    .font(Typeface.lead)
                    .multilineTextAlignment(.leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .fixedSize(horizontal: false, vertical: true)
                if let value {
                    Text(value ?? "Not set")
                        .font(value == nil ? Typeface.callout : Typeface.lead)
                        .foregroundStyle(value == nil ? Color.inkMuted : Color.ink)
                        .monospacedDigit()
                        .lineLimit(1)
                        .padding(.horizontal, Spacing.m)
                        .frame(minWidth: 96, minHeight: 44)
                        .background(Color.black.opacity(0.18), in: .rect(cornerRadius: 3))
                }
                ActionArrow()
            }
            .padding(.vertical, Spacing.l)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .overlay(alignment: .bottom) { Rule() }
        .accessibilityElement(children: .combine)
        .accessibilityHint("Opens \(title)")
    }
}

/// The blue arrow button from the design.
struct ActionArrow: View {
    var body: some View {
        Image(systemName: "arrow.right")
            .font(.system(size: 18, weight: .medium))
            .foregroundStyle(.white)
            .frame(width: 52, height: 44)
            .background(Color.action, in: .rect(cornerRadius: 10))
            .accessibilityHidden(true)
    }
}

/// The way into Training zones from Analyze and Profile: the three settings at a glance.
struct TrainingZonesCard: View {
    @Environment(Session.self) private var session
    @State private var overview: ThresholdOverview?

    var body: some View {
        NavigationLink(value: PlanRoute.trainingZones) {
            VStack(alignment: .leading, spacing: Spacing.l) {
                HStack(alignment: .center, spacing: Spacing.m) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Training zones").font(Typeface.title2)
                        Text("FTP and heart rates behind every zone and analysis")
                            .font(Typeface.caption).foregroundStyle(.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 0)
                    ActionArrow()
                }
                HStack(alignment: .top, spacing: Spacing.l) {
                    figure("FTP", overview?.ftp.map { "\($0.watts) W" })
                    figure("LTHR", overview?.thresholdHr.map { "\($0) bpm" })
                    figure("MHR", overview?.maxHr.map { "\($0) bpm" })
                }
            }
            .card(padding: Spacing.l)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityHint("Opens training zones to view or change them")
        .task(id: session.dataVersion) { overview = try? await session.thresholds() }
    }

    private func figure(_ label: String, _ value: String?) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(Typeface.caption).foregroundStyle(.inkMuted)
            Text(value ?? "Not set").font(value == nil ? Typeface.callout : Typeface.headline).monospacedDigit()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

// MARK: - One setting

/// One setting: its value, a way to change it, a suggestion from recent rides,
/// and markers from your rides showing how it's moving.
struct ThresholdDetailView: View {
    @Environment(Session.self) private var session
    let metric: ThresholdMetric

    @AppStorage("thresholds.range") private var range = "6m"
    @AppStorage("thresholds.hrTarget") private var hrTarget = 160
    @State private var markerKey: String?
    @State private var trends: ThresholdTrends?
    @State private var ftpState: FtpState?
    @State private var problem: APIError?
    @State private var notice: String?
    @State private var selected: Int?
    @State private var watts: Int? = 250
    @State private var effective = Date()
    @State private var fromTest = false
    @State private var bpm = 165
    @State private var loadedSetting = false

    private struct LoadKey: Hashable {
        let range: String
        let hrTarget: Int
        let dataVersion: Int
    }

    private var current: Int? {
        switch metric {
        case .ftp: ftpState?.current?.watts
        case .thresholdHr: session.account?.profile.thresholdHr
        case .maxHr: session.account?.profile.maxHr
        }
    }

    private var bpmRange: ClosedRange<Int> { metric == .maxHr ? 120...230 : 100...220 }

    var body: some View {
        Page {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text(metric.shortTitle).font(Typeface.title).accessibilityAddTraits(.isHeader)
                Text(metric.explanation).font(Typeface.callout).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            currentValue
            // Progress first: how the rides say this setting is moving.
            if let trends { trendsSection(trends) }
            if let estimate = trends?.estimate { estimateCard(estimate) }
            VStack(alignment: .leading, spacing: Spacing.m) {
                Eyebrow("Change your \(metric == .ftp ? "FTP" : metric.shortTitle.lowercased())")
                editor
                FormAlert(message: problem?.errorDescription)
                FormAlert(message: notice, tone: .info)
            }
            if metric == .ftp { ftpHistory }
            if let zones = trends?.zones {
                ZoneTable(title: metric == .ftp ? "Power zones" : "Heart rate zones", zones: zones, isPower: metric == .ftp)
            }
        }
        .navigationTitle(metric.shortTitle)
        .navigationBarTitleDisplayMode(.inline)
        .task(id: LoadKey(range: range, hrTarget: hrTarget, dataVersion: session.dataVersion)) { await load() }
    }

    // MARK: Value and editing

    private var currentValue: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Text("Current").font(Typeface.caption).foregroundStyle(.inkMuted)
            Text(current.map { "\($0) \(metric.unit)" } ?? "Not set")
                .font(Typeface.figure).monospacedDigit()
            if metric == .ftp, let record = ftpState?.current {
                Text("Since \(DateText.readable(record.effectiveDate)) · \(record.sourceLabel)").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
        }
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private var editor: some View {
        if metric == .ftp {
            VStack(alignment: .leading, spacing: Spacing.m) {
                FtpStepper(value: $watts)
                DatePicker("Applies from", selection: $effective, in: ...Date(), displayedComponents: .date)
                    .font(Typeface.label)
                Toggle(isOn: $fromTest) { Text("This came from a test I did") }.toggleStyle(CheckboxToggleStyle())
                Button("Save FTP") { Task { await saveFtp(watts, source: fromTest ? "test" : "entered", on: effective) } }
                    .buttonStyle(.primary)
            }
            .scrollBlur(.uniform)
        } else {
            VStack(alignment: .leading, spacing: Spacing.m) {
                HStack(spacing: Spacing.s) {
                    stepButton("minus", label: "1 bpm lower") { bpm = max(bpmRange.lowerBound, bpm - 1) }
                    Text("\(bpm) bpm")
                        .font(Typeface.title2).monospacedDigit()
                        .frame(minWidth: 110, minHeight: 44)
                        .background(Color.black.opacity(0.18), in: .rect(cornerRadius: 3))
                        .accessibilityHidden(true)
                    stepButton("plus", label: "1 bpm higher") { bpm = min(bpmRange.upperBound, bpm + 1) }
                }
                .accessibilityElement(children: .contain)
                .accessibilityLabel("\(metric.shortTitle), \(bpm) beats per minute")
                .accessibilityAdjustableAction { direction in
                    switch direction {
                    case .increment: bpm = min(bpmRange.upperBound, bpm + 1)
                    case .decrement: bpm = max(bpmRange.lowerBound, bpm - 1)
                    @unknown default: break
                    }
                }
                Button("Save \(bpm) bpm") { Task { await saveHeartRate(bpm) } }.buttonStyle(.primary)
                if current != nil {
                    Button("Clear \(metric.shortTitle.lowercased())") { Task { await saveHeartRate(nil) } }
                        .buttonStyle(.quiet)
                }
            }
        }
    }

    private func stepButton(_ symbol: String, label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.body.weight(.semibold))
                .frame(width: 44, height: 44)
                .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(Color.chipBorder, lineWidth: 1))
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
    }

    private func estimateCard(_ estimate: ThresholdTrends.Estimate) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Eyebrow("Suggested from your rides")
            Text(estimate.display).font(Typeface.figure).monospacedDigit()
            if let comparison = estimate.comparison { Text(comparison) }
            Text(estimate.explanation).font(Typeface.callout).foregroundStyle(.inkMuted)
                .fixedSize(horizontal: false, vertical: true)
            if estimate.value != current {
                Button("Use \(estimate.display)") {
                    Task {
                        if metric == .ftp {
                            await saveFtp(estimate.value, source: "estimate", on: Date())
                        } else {
                            await saveHeartRate(estimate.value)
                        }
                    }
                }
                .buttonStyle(.secondary)
                .padding(.top, Spacing.xs)
            }
        }
        .card(padding: Spacing.l)
    }

    // MARK: Markers

    @ViewBuilder
    private func trendsSection(_ trends: ThresholdTrends) -> some View {
        let marker = trends.markers.first { $0.key == markerKey } ?? trends.markers.first
        VStack(alignment: .leading, spacing: Spacing.m) {
            HStack(alignment: .firstTextBaseline) {
                Eyebrow("In your rides")
                Spacer()
                Menu {
                    ForEach(trends.ranges) { option in
                        Button { range = option.key } label: {
                            if option.key == trends.range { Label(option.label.capitalizedFirst, systemImage: "checkmark") }
                            else { Text(option.label.capitalizedFirst) }
                        }
                    }
                } label: {
                    HStack(spacing: Spacing.xs) {
                        Text(trends.rangeLabel.capitalizedFirst)
                        Image(systemName: "chevron.down").font(.footnote.weight(.semibold))
                    }
                    .font(Typeface.callout)
                    .foregroundStyle(Color.chartLine)
                    .frame(minHeight: Metrics.touch)
                }
                .accessibilityLabel("Range: \(trends.rangeLabel)")
            }
            if trends.markers.count > 1 {
                FlowLayout {
                    ForEach(trends.markers) { option in
                        Chip(title: option.label, selected: option.key == marker?.key, dimmed: option.points.isEmpty) {
                            markerKey = option.key
                            selected = nil
                        }
                    }
                }
            }
            if marker?.key == "power_at_hr" {
                HStack(spacing: Spacing.s) {
                    Text("Heart rate").font(Typeface.label)
                    stepButton("minus", label: "5 bpm lower") { hrTarget = max(100, hrTarget - 5) }
                    Text("\(hrTarget) bpm").monospacedDigit().frame(minWidth: 72)
                    stepButton("plus", label: "5 bpm higher") { hrTarget = min(200, hrTarget + 5) }
                }
            }
            if let marker { markerBody(marker, trends: trends) }
        }
        .scrollBlur(.uniform)
    }

    @ViewBuilder
    private func markerBody(_ marker: TrendMarker, trends: ThresholdTrends) -> some View {
        if marker.points.isEmpty {
            Text(trends.ridesInRange == 0
                 ? "No rides with recorded samples in the \(trends.rangeLabel). Import a .fit file from a ride to see this."
                 : (marker.missingReason ?? "None of these rides has this measurement."))
                .foregroundStyle(.inkMuted)
                .fixedSize(horizontal: false, vertical: true)
                .card(padding: Spacing.l)
        } else {
            let points = marker.points.compactMap { point -> DatedPoint? in
                guard let day = point.day else { return nil }
                return DatedPoint(id: point.activityId, day: day, value: point.value, display: point.display, label: point.label)
            }
            let reference = referenceSteps(for: marker)
            DatedLineChart(points: points, unit: marker.unit, reference: reference, selected: $selected)
                .accessibilityLabel("\(marker.label) by ride, \(marker.unit)")
            HStack(spacing: Spacing.l) {
                HStack(spacing: Spacing.s) {
                    Capsule().fill(Color.chartLine).frame(width: 24, height: 2)
                    Text("Each ride")
                }
                if !reference.isEmpty {
                    HStack(spacing: Spacing.s) {
                        Path { path in
                            path.move(to: CGPoint(x: 0, y: 1))
                            path.addLine(to: CGPoint(x: 24, y: 1))
                        }
                        .stroke(Color.ink.opacity(0.6), style: StrokeStyle(lineWidth: 1.4, dash: [5, 4]))
                        .frame(width: 24, height: 2)
                        Text(metric.settingName)
                    }
                }
            }
            .font(Typeface.caption)
            .accessibilityElement(children: .combine)
            if let point = marker.points.first(where: { $0.activityId == selected }) ?? marker.points.last {
                Text("\(point.label) · \(point.name): \(point.display)").font(Typeface.callout)
            }
            if let summary = marker.summary {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    if let change = summary.change { Text(change).monospacedDigit() }
                    Text("Best in the \(trends.rangeLabel): \(summary.best)").font(Typeface.callout).foregroundStyle(.inkMuted)
                }
            }
        }
        if marker.missing > 0, !marker.points.isEmpty, let reason = marker.missingReason {
            Text("\(marker.missing) ride\(marker.missing == 1 ? "" : "s") in this range left out: \(reason)")
                .font(Typeface.caption).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        }
        Text(marker.definition).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
    }

    /// The setting drawn behind the marker it's most directly comparable with.
    private func referenceSteps(for marker: TrendMarker) -> [ReferenceStep] {
        guard let trends else { return [] }
        switch (metric, marker.key) {
        case (.ftp, "best_20min"):
            return trends.settingHistory.compactMap { step in
                DateText.day(step.date).map { ReferenceStep(start: $0, value: Double(step.value)) }
            }
        case (.thresholdHr, _), (.maxHr, _):
            return current.map { [ReferenceStep(start: .distantPast, value: Double($0))] } ?? []
        default:
            return []
        }
    }

    // MARK: FTP history

    @ViewBuilder
    private var ftpHistory: some View {
        if let history = ftpState?.history, !history.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                Eyebrow("FTP history").padding(.bottom, Spacing.s)
                Rule()
                ForEach(history) { record in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("\(record.watts) W").monospacedDigit()
                            Text("From \(DateText.readable(record.effectiveDate)) · \(record.sourceLabel)").font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                        Spacer()
                        Button { Task { try? await session.deleteFtp(id: record.id) } } label: {
                            Image(systemName: "xmark").frame(width: 44, height: 44)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Delete \(record.watts) watts from \(DateText.readable(record.effectiveDate))")
                    }
                    .padding(.vertical, Spacing.s)
                    .overlay(alignment: .bottom) { Rule() }
                }
                Text("Each ride uses the FTP that applied on its date.").font(Typeface.caption).foregroundStyle(.inkMuted)
                    .padding(.top, Spacing.s)
            }
        }
    }

    // MARK: Loading and saving

    private func load() async {
        do {
            async let loadedTrends = session.thresholdTrends(metric, range: range, heartRate: hrTarget)
            if metric == .ftp { ftpState = try await session.ftpState() }
            trends = try await loadedTrends
            if !loadedSetting {
                loadedSetting = true
                if metric == .ftp, let watts = ftpState?.current?.watts { self.watts = watts }
                if metric != .ftp { bpm = current ?? trends?.estimate?.value ?? (metric == .maxHr ? 190 : 165) }
            }
            problem = nil
        } catch APIError.rejected(_, let fields) where fields["hr"] != nil {
            hrTarget = 160
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }

    private func saveFtp(_ value: Int?, source: String, on day: Date) async {
        guard let value else { return }
        problem = nil
        do {
            _ = try await session.saveFtp(FtpInput(watts: value, effectiveDate: DateText.string(from: day), source: source))
            watts = value
            notice = "Saved \(value) W."
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }

    private func saveHeartRate(_ value: Int?) async {
        problem = nil
        do {
            try await session.setHeartRate(metric, to: value)
            if let value { bpm = value }
            notice = value.map { "Saved \($0) bpm." } ?? "\(metric.shortTitle) cleared."
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }
}

// MARK: - Zones

/// Zones as a table: number, name, range, and share of the threshold (and of max).
struct ZoneTable: View {
    let title: String
    let zones: [ZoneBand]
    let isPower: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Eyebrow(title).padding(.bottom, Spacing.s)
            Rule()
            ForEach(zones) { zone in
                HStack(alignment: .center, spacing: Spacing.m) {
                    Text("Z\(zone.zone)")
                        .font(Typeface.label)
                        .foregroundStyle(Color.onCream)
                        .frame(width: 36, height: 26)
                        .background(isPower ? ZoneColor.power(zone.zone) : ZoneColor.heartRate(zone.zone), in: .rect(cornerRadius: 3))
                    VStack(alignment: .leading, spacing: 2) {
                        Text(zone.label)
                        Text([zone.ofThreshold, zone.ofMax].compactMap { $0 }.joined(separator: " · "))
                            .font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                    Spacer(minLength: Spacing.s)
                    Text(zone.range).monospacedDigit()
                }
                .padding(.vertical, Spacing.s)
                .overlay(alignment: .bottom) { Rule() }
                .accessibilityElement(children: .combine)
            }
        }
    }
}

/// Heart-rate zones from threshold heart rate, the ones every ride's analysis uses.
struct HeartRateZonesView: View {
    @Environment(Session.self) private var session
    @State private var overview: ThresholdOverview?
    @State private var problem: String?

    var body: some View {
        Page {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Heart rate zones").font(Typeface.title).accessibilityAddTraits(.isHeader)
                Text("Calculated from your threshold heart rate, and used in every ride's heart-rate analysis. To move them, change your threshold heart rate.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            if let overview {
                if let zones = overview.hrZones, let threshold = overview.thresholdHr {
                    ZoneTable(title: "From your LTHR of \(threshold) bpm", zones: zones, isPower: false)
                    if overview.maxHr == nil {
                        Text("Add your maximal heart rate to see each zone as a share of it too.")
                            .font(Typeface.callout).foregroundStyle(.inkMuted)
                    }
                    NavigationLink("Change threshold heart rate", value: ThresholdRoute.setting(.thresholdHr))
                        .buttonStyle(.secondary)
                } else {
                    EmptyStateCard(
                        title: "Set your threshold heart rate first",
                        message: "Heart-rate zones are fractions of it. Baseline can suggest one from a hard ride with heart rate."
                    ) {
                        NavigationLink("Set threshold heart rate", value: ThresholdRoute.setting(.thresholdHr))
                            .buttonStyle(.primary)
                    }
                }
                if let zones = overview.powerZones {
                    ZoneTable(title: "Power zones, from your FTP", zones: zones, isPower: true)
                }
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 160)
            }
        }
        .navigationTitle("Zones")
        .navigationBarTitleDisplayMode(.inline)
        .task(id: session.dataVersion) {
            do {
                overview = try await session.thresholds()
                problem = nil
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }
}
