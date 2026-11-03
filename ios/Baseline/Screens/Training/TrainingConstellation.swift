import SwiftUI

/// The last 8 weeks, like a contributions graph: 4 rows of two weeks, one square
/// per day, one colour, brighter the more training that day. Brightness comes from effort points
/// (time × intensity × sport weight, calculated on the server), so a short hard
/// swim and a long easy ride can light a square equally. Tap a day for its sessions.
struct TrainingConstellation: View {
    @Environment(Session.self) private var session
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var calendar: TrainingCalendar?
    @State private var problem: String?
    @State private var selected: String?
    @State private var revealed = false

    private static let gap: CGFloat = 4
    private static let labelWidth: CGFloat = 40
    private static let columnsPerRow = 14

    // Each piece blurs on its own as it scrolls under the header (see BlurStack).
    var body: some View {
        BlurStack(spacing: Spacing.m) {
            if let calendar {
                headerRow(calendar.summary)
                grid(calendar)
                legend(calendar)
                if let day = calendar.days.first(where: { $0.date == selected }) {
                    DayDetail(day: day)
                }
                explanation(calendar)
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 220).scrollBlur(.uniform)
            }
        }
        .task(id: session.dataVersion) { await load() }
    }

    private func load() async {
        do {
            calendar = try await session.trainingCalendar()
            problem = nil
            if !revealed {
                withAnimation(reduceMotion ? nil : .easeOut(duration: 0.9)) { revealed = true }
            }
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    // MARK: Header

    /// Last week's hours.
    private func headerRow(_ summary: TrainingCalendar.Summary) -> some View {
        HStack(alignment: .center, spacing: Spacing.m) {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.xs) {
                Text("Last week:").font(Typeface.callout).foregroundStyle(.inkMuted)
                Text(hours(summary.lastWeekHours)).font(Typeface.title2).monospacedDigit()
            }
            .accessibilityElement(children: .combine)
            .accessibilityHint(summary.lastWeekLabel)
            Spacer(minLength: 0)
        }
    }

    /// "6 h", "6.5 h", or "45 min" under an hour.
    private func hours(_ value: Double) -> String {
        if value > 0 && value < 1 { return "\(Int((value * 60).rounded())) min" }
        return "\(value.formatted(.number.precision(.fractionLength(0...1)))) h"
    }

    private func explanation(_ calendar: TrainingCalendar) -> some View {
        let assumed = calendar.summary.assumedSessions
        let assumedNote: String = assumed == 0 ? "" :
            "\(assumed) session\(assumed == 1 ? "" : "s") in these 8 weeks had no power or heart rate to measure, so an endurance effort is assumed."
        return DisclosureGroup("How effort is counted") {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text(calendar.definition)
                if !assumedNote.isEmpty { Text(assumedNote).foregroundStyle(.inkMuted) }
                Text("Calculation \(calendar.calculationVersion)").foregroundStyle(.inkMuted)
            }
            .font(Typeface.callout)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.top, Spacing.s)
        }
        .font(Typeface.callout)
        .scrollBlur(.uniform)
    }

    // MARK: Grid

    /// 4 rows of two weeks (14 days), oldest at the top. Each row starts on the
    /// profile's week start, so the columns are weekdays; days after today are blank.
    private func rows(_ calendar: TrainingCalendar) -> [[TrainingCalendar.Day?]] {
        var cells: [TrainingCalendar.Day?] = calendar.days.map { $0 }
        while cells.count % Self.columnsPerRow != 0 { cells.append(nil) }
        return stride(from: 0, to: cells.count, by: Self.columnsPerRow).map { Array(cells[$0..<($0 + Self.columnsPerRow)]) }
    }

    private static func cellSize(width: CGFloat) -> CGFloat {
        let available = width - labelWidth - gap
        return max(10, min(24, (available - gap * CGFloat(columnsPerRow - 1)) / CGFloat(columnsPerRow)))
    }

    private func grid(_ calendar: TrainingCalendar) -> some View {
        let rows = rows(calendar)
        let letters = calendar.weekStart == "monday" ? ["M", "T", "W", "T", "F", "S", "S"] : ["S", "M", "T", "W", "T", "F", "S"]
        return GeometryReader { geometry in
            let cell = Self.cellSize(width: geometry.size.width)
            VStack(alignment: .leading, spacing: Self.gap) {
                HStack(spacing: Self.gap) {
                    Color.clear.frame(width: Self.labelWidth, height: 12)
                    ForEach(0..<Self.columnsPerRow, id: \.self) { column in
                        Text(letters[column % 7]).font(.system(size: 9, weight: .medium)).foregroundStyle(.inkMuted)
                            .frame(width: cell)
                    }
                }
                .accessibilityHidden(true)
                ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                    HStack(spacing: Self.gap) {
                        Text(rowLabel(row)).font(.system(size: 10, weight: .medium)).foregroundStyle(.inkMuted)
                            .frame(width: Self.labelWidth, alignment: .leading)
                            .accessibilityHidden(true)
                        ForEach(0..<Self.columnsPerRow, id: \.self) { column in
                            square(row[column], calendar: calendar, size: cell, column: index * Self.columnsPerRow + column,
                                   of: rows.count * Self.columnsPerRow)
                        }
                    }
                }
            }
        }
        .aspectRatio(gridAspect(rows: max(rows.count, 1)), contentMode: .fit)
        // Shapes and text only, so it can take the per-pixel blur under the header.
    }

    /// Width ÷ height of the grid, so it keeps square cells at any phone width.
    private func gridAspect(rows: Int) -> CGFloat {
        let reference: CGFloat = 360
        let cell = Self.cellSize(width: reference)
        let height = 12 + Self.gap + CGFloat(rows) * cell + CGFloat(rows) * Self.gap
        return reference / height
    }

    /// The date the row starts, e.g. "Sep 7".
    private func rowLabel(_ row: [TrainingCalendar.Day?]) -> String {
        guard let first = row.compactMap({ $0 }).first, let date = DateText.day(first.date) else { return "" }
        return date.formatted(.dateTime.month(.abbreviated).day())
    }

    @ViewBuilder
    private func square(_ day: TrainingCalendar.Day?, calendar: TrainingCalendar, size: CGFloat, column: Int, of count: Int) -> some View {
        if let day {
            let isSelected = day.date == selected
            let isToday = day.date == calendar.today
            let corner = size * 0.22
            let delay = Double(column) / Double(max(count, 1)) * 0.6
            RoundedRectangle(cornerRadius: corner)
                .fill(EffortColor.color(day.shade))
                .frame(width: size, height: size)
                .shadow(color: day.shade >= 0.85 ? EffortColor.top.opacity(0.6) : .clear, radius: 3)
                .overlay {
                    if isSelected || isToday {
                        RoundedRectangle(cornerRadius: corner).stroke(Color.ink, lineWidth: isSelected ? 1.6 : 1)
                    }
                }
                // Columns appear left to right, like the weeks filling in.
                .opacity(revealed ? 1 : 0)
                .scaleEffect(revealed ? 1 : 0.4)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.35).delay(delay), value: revealed)
                .onTapGesture {
                    withAnimation(.snappy(duration: 0.2)) { selected = selected == day.date ? nil : day.date }
                }
                .sensoryFeedback(.selection, trigger: isSelected)
                .accessibilityLabel(dayLabel(day))
                .accessibilityAddTraits(.isButton)
        } else {
            Color.clear.frame(width: size, height: size)
        }
    }

    private func dayLabel(_ day: TrainingCalendar.Day) -> String {
        let date = DateText.day(day.date)?.formatted(date: .complete, time: .omitted) ?? day.date
        if day.sessions == 0 { return "\(date): nothing recorded" }
        return "\(date): \(day.sessions) session\(day.sessions == 1 ? "" : "s"), \(day.points) effort points"
    }

    // MARK: Legend

    private func legend(_ calendar: TrainingCalendar) -> some View {
        let shares: String = calendar.summary.bySport.map { "\($0.label) \(Int(($0.share * 100).rounded()))%" }.joined(separator: ", ")
        let biggest: String = calendar.summary.hardestDay.map { "Biggest day: \($0.label), \($0.points) points" } ?? ""
        return VStack(alignment: .leading, spacing: Spacing.s) {
            if !shares.isEmpty {
                Text(shares).foregroundStyle(.inkMuted)
            }
            if !biggest.isEmpty {
                Text(biggest).foregroundStyle(.inkMuted)
            }
        }
        .font(Typeface.caption)
        .accessibilityElement(children: .combine)
    }
}

/// One colour for every sport: dim slate-blue for a light day to a bright, rich
/// blue for a big one, chosen to sit with the app's slate background and the
/// blue action buttons.
enum EffortColor {
    private static let stops: [(Double, (Double, Double, Double))] = [
        (0.00, (0x2A, 0x3F, 0x55)),
        (0.35, (0x2C, 0x5E, 0x8E)),
        (0.70, (0x37, 0x84, 0xC9)),
        (1.00, (0x5C, 0xB4, 0xFF)),
    ]
    static let top = Color(hex: 0x5CB4FF)

    static func color(_ shade: Double) -> Color {
        guard shade > 0 else { return Color.white.opacity(0.06) }
        let t = min(1, max(0, shade))
        let upper = stops.firstIndex { $0.0 >= t } ?? stops.count - 1
        let lower = max(0, upper - 1)
        let (t0, c0) = stops[lower]
        let (t1, c1) = stops[upper]
        let f = t1 > t0 ? (t - t0) / (t1 - t0) : 0
        func mix(_ a: Double, _ b: Double) -> Double { (a + (b - a) * f) / 255 }
        return Color(.sRGB, red: mix(c0.0, c1.0), green: mix(c0.1, c1.1), blue: mix(c0.2, c1.2))
    }
}

/// The tapped day: its total and each session, hardest first, with how it was scored.
private struct DayDetail: View {
    let day: TrainingCalendar.Day

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            HStack(alignment: .firstTextBaseline) {
                Text(DateText.day(day.date)?.formatted(.dateTime.weekday(.wide).month(.abbreviated).day()) ?? day.date)
                    .font(Typeface.label)
                Spacer()
                if day.sessions > 0 {
                    Text("\(day.points) effort points").font(Typeface.label).monospacedDigit().foregroundStyle(EffortColor.top)
                }
            }
            if day.items.isEmpty {
                Text("Nothing recorded. That's not assumed to be a rest day; it may just not be imported.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            ForEach(day.items) { item in
                NavigationLink(value: item.activityId) { row(item) }
                    .buttonStyle(.plain)
                    .accessibilityElement(children: .combine)
                    .accessibilityHint("Opens the session")
            }
        }
        .padding(Spacing.m)
        .background(Color.surface, in: .rect(cornerRadius: 10))
        .transition(.opacity.combined(with: .move(edge: .top)))
    }

    private func row(_ item: TrainingCalendar.Session) -> some View {
        HStack(alignment: .center, spacing: Spacing.m) {
            if let sport = SportView(rawValue: item.sport) {
                SportIcon(sport: sport, size: 26)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(item.name).lineLimit(1)
                Text(subtitle(item)).font(Typeface.caption).foregroundStyle(.inkMuted).lineLimit(2)
            }
            Spacer(minLength: Spacing.s)
            VStack(alignment: .trailing, spacing: 3) {
                Text(item.points.map { "\($0)" } ?? "—").font(Typeface.headline).monospacedDigit()
                share(item)
            }
            Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.inkMuted)
        }
        .padding(.vertical, Spacing.xs)
        .contentShape(.rect)
    }

    private func subtitle(_ item: TrainingCalendar.Session) -> String {
        var parts: [String] = []
        if let minutes = item.minutes {
            parts.append(minutes >= 60 ? "\(minutes / 60) h \(String(format: "%02d", minutes % 60)) min" : "\(minutes) min")
        }
        parts.append(item.intensityLabel)
        switch item.basis {
        case "power": parts.append("from power")
        case "heart rate": parts.append("from heart rate")
        case "assumed": parts.append("intensity assumed")
        default: break
        }
        if item.weight != 1 {
            let weight: String = item.weight.formatted(.number.precision(.fractionLength(0...1)))
            parts.append("×\(weight) for \(item.sport == "swimming" ? "swimming" : "running")")
        }
        return parts.joined(separator: " · ")
    }

    /// A small bar: this session's share of the day.
    private func share(_ item: TrainingCalendar.Session) -> some View {
        let fraction: Double = day.points > 0 ? Double(item.points ?? 0) / Double(day.points) : 0
        return Capsule().fill(Color.white.opacity(0.1)).frame(width: 44, height: 4)
            .overlay(alignment: .leading) {
                Capsule().fill(EffortColor.top).frame(width: 44 * fraction, height: 4)
            }
            .accessibilityHidden(true)
    }
}
