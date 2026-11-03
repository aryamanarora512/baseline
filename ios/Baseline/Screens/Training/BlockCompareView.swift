import SwiftUI

/// Training block time machine: two periods side by side, per sport, with the
/// change and the sessions behind every number.
struct BlockCompareView: View {
    @Environment(Session.self) private var session
    @State private var preset = Preset.fourWeeks
    @State private var customA = Self.defaultRange(daysBack: 56, length: 28)
    @State private var customB = Self.defaultRange(daysBack: 28, length: 28)
    @State private var comparison: BlockComparison?
    @State private var problem: String?
    @State private var showingSessions = false

    enum Preset: String, CaseIterable, Identifiable {
        case fourWeeks, months, quarters, custom
        var id: String { rawValue }
        var label: String {
            switch self {
            case .fourWeeks: "4 weeks"
            case .months: "Months"
            case .quarters: "3 months"
            case .custom: "Custom"
            }
        }
    }

    private struct Key: Hashable { let a: ClosedRange<Date>; let b: ClosedRange<Date>; let version: Int }

    private static func defaultRange(daysBack: Int, length: Int) -> ClosedRange<Date> {
        let today = Calendar.current.startOfDay(for: Date())
        let start = Calendar.current.date(byAdding: .day, value: -daysBack + 1, to: today)!
        let end = Calendar.current.date(byAdding: .day, value: length - 1, to: start)!
        return start...min(end, today)
    }

    /// Block A (earlier) and block B (later) for the chosen preset.
    private var blocks: (a: ClosedRange<Date>, b: ClosedRange<Date>) {
        let calendar = Calendar.current
        let today = calendar.startOfDay(for: Date())
        switch preset {
        case .fourWeeks:
            return (Self.defaultRange(daysBack: 56, length: 28), Self.defaultRange(daysBack: 28, length: 28))
        case .months, .quarters:
            // Whole calendar months, ending with last month, so both blocks are complete.
            let months = preset == .months ? 1 : 3
            let thisMonth = calendar.date(from: calendar.dateComponents([.year, .month], from: today))!
            let bStart = calendar.date(byAdding: .month, value: -months, to: thisMonth)!
            let aStart = calendar.date(byAdding: .month, value: -months, to: bStart)!
            let day = DateComponents(day: -1)
            return (aStart...calendar.date(byAdding: day, to: bStart)!, bStart...calendar.date(byAdding: day, to: thisMonth)!)
        case .custom:
            return (customA, customB)
        }
    }

    var body: some View {
        Page {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Training blocks").font(Typeface.title).accessibilityAddTraits(.isHeader)
                Text("Two periods side by side: what changed, by how much, and the sessions behind every number.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            FlowLayout {
                ForEach(Preset.allCases) { option in
                    Chip(title: option.label, selected: preset == option) { preset = option }
                }
            }
            if preset == .custom {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    rangePicker("Block A", range: $customA)
                    rangePicker("Block B", range: $customB)
                }
            }
            if let comparison {
                blockHeaders(comparison)
                if let note = comparison.note {
                    Text(note).font(Typeface.caption).foregroundStyle(.inkMuted)
                }
                if comparison.sports.isEmpty {
                    Text("Nothing recorded in either block.").foregroundStyle(.inkMuted).card(padding: Spacing.l)
                }
                ForEach(comparison.sports) { sport in sportCard(sport) }
                if !comparison.bestEfforts.isEmpty { effortsCard(comparison) }
                sessions(comparison)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 200)
            }
        }
        .navigationTitle("Training blocks")
        .navigationBarTitleDisplayMode(.inline)
        .task(id: Key(a: blocks.a, b: blocks.b, version: session.dataVersion)) {
            do {
                comparison = try await session.compareBlocks(a: blocks.a, b: blocks.b)
                problem = nil
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }

    private func rangePicker(_ title: String, range: Binding<ClosedRange<Date>>) -> some View {
        HStack(spacing: Spacing.s) {
            Text(title).font(Typeface.label).frame(width: 64, alignment: .leading)
            DatePicker("", selection: Binding(get: { range.wrappedValue.lowerBound },
                                              set: { range.wrappedValue = $0...max($0, range.wrappedValue.upperBound) }),
                       in: ...Date(), displayedComponents: .date).labelsHidden()
            Text("to").foregroundStyle(.inkMuted)
            DatePicker("", selection: Binding(get: { range.wrappedValue.upperBound },
                                              set: { range.wrappedValue = min(range.wrappedValue.lowerBound, $0)...$0 }),
                       in: ...Date(), displayedComponents: .date).labelsHidden()
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(title)
    }

    private func blockHeaders(_ comparison: BlockComparison) -> some View {
        HStack(spacing: Spacing.s) {
            blockHeader("A", comparison.a, color: Color.ink.opacity(0.55))
            blockHeader("B", comparison.b, color: Color.chartLine)
        }
    }

    private func blockHeader(_ letter: String, _ block: BlockComparison.Block, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text("Block \(letter)").font(Typeface.caption).foregroundStyle(color)
            Text(block.label).font(Typeface.label).fixedSize(horizontal: false, vertical: true)
            Text("\(block.sessions) sessions").font(Typeface.caption).foregroundStyle(.inkMuted)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(Spacing.m)
        .background(Color.surface, in: .rect(cornerRadius: 8))
        .overlay(alignment: .top) { Rectangle().fill(color).frame(height: 2).clipShape(.rect(cornerRadius: 1)) }
    }

    private func sportCard(_ sport: BlockComparison.SportRows) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: Spacing.s) {
                Circle().fill(SportColor.of(sport.sport)).frame(width: 9, height: 9)
                Text(sport.label).font(Typeface.headline)
            }
            .padding(.bottom, Spacing.s)
            ForEach(sport.rows) { row in comparisonRow(row.label, a: row.a, b: row.b, change: row.changePercent) }
        }
        .card(padding: Spacing.l)
    }

    private func effortsCard(_ comparison: BlockComparison) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Cycling best efforts").font(Typeface.headline).padding(.bottom, Spacing.s)
            ForEach(comparison.bestEfforts) { effort in
                comparisonRow(effort.label, a: effort.a ?? "—", b: effort.b ?? "—", change: effort.changePercent)
            }
            Text("The highest average power over each duration in any ride of the block.")
                .font(Typeface.caption).foregroundStyle(.inkMuted).padding(.top, Spacing.s)
        }
        .card(padding: Spacing.l)
    }

    private func comparisonRow(_ label: String, a: String, b: String, change: Double?) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label).foregroundStyle(.inkMuted).frame(width: 74, alignment: .leading)
            Text(a).monospacedDigit().foregroundStyle(.inkMuted).frame(maxWidth: .infinity, alignment: .leading)
            Text(b).monospacedDigit().frame(maxWidth: .infinity, alignment: .leading)
            Text(changeText(change)).font(Typeface.label).monospacedDigit()
                .foregroundStyle(.ink)
                .frame(width: 64, alignment: .trailing)
        }
        .font(Typeface.callout)
        .padding(.vertical, Spacing.s)
        .overlay(alignment: .top) { Rule() }
        .accessibilityElement(children: .combine)
    }

    private func changeText(_ change: Double?) -> String {
        guard let change else { return "" }
        if abs(change) < 0.5 { return "same" }
        return "\(change > 0 ? "+" : "−")\(abs(change).formatted(.number.precision(.fractionLength(0))))%"
    }

    private func sessions(_ comparison: BlockComparison) -> some View {
        DisclosureGroup(isExpanded: $showingSessions) {
            HStack(alignment: .top, spacing: Spacing.m) {
                list("Block A", comparison.a.activities)
                list("Block B", comparison.b.activities)
            }
            .padding(.top, Spacing.s)
        } label: {
            Text("The sessions behind it").font(Typeface.headline)
        }
        .font(Typeface.callout)
    }

    private func list(_ title: String, _ activities: [BlockComparison.Block.Listed]) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(title).font(Typeface.caption).foregroundStyle(.inkMuted).padding(.bottom, Spacing.xs)
            ForEach(activities) { activity in
                NavigationLink(value: activity.activityId) {
                    HStack(spacing: Spacing.xs) {
                        Circle().fill(SportColor.of(activity.sport)).frame(width: 6, height: 6)
                        Text(activity.label).font(Typeface.caption).monospacedDigit()
                        Text(SportColor.label(activity.sport)).font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                    .frame(maxWidth: .infinity, minHeight: 28, alignment: .leading)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(activity.name), \(activity.label)")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
