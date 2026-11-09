import SwiftUI

/// Where each day sits. Plain numbers, so the geometry can be tested without a screen.
struct PathLayout: Sendable {
    let pageWidth: CGFloat

    /// Rest days sit on this line, and the heaviest session rises this far above it.
    static let lineY: CGFloat = 118
    static let rise: CGFloat = 90
    static let height: CGFloat = 164

    var dayWidth: CGFloat { pageWidth / 7 }

    func point(index: Int, height: Double) -> CGPoint {
        CGPoint(x: (CGFloat(index) + 0.5) * dayWidth, y: Self.lineY - CGFloat(height) * Self.rise)
    }
}

/// A smooth line through the days. A spline, so it flows, but it never sinks below the rest line.
struct PathCurve: Shape {
    let points: [CGPoint]
    let lowest: CGFloat

    func path(in rect: CGRect) -> Path {
        var path = Path()
        guard let first = points.first else { return path }
        path.move(to: first)
        for index in 0..<max(0, points.count - 1) {
            let before = points[max(index - 1, 0)], from = points[index], to = points[index + 1], after = points[min(index + 2, points.count - 1)]
            let control1 = CGPoint(x: from.x + (to.x - before.x) / 6, y: min(lowest, from.y + (to.y - before.y) / 6))
            let control2 = CGPoint(x: to.x - (after.x - from.x) / 6, y: min(lowest, to.y - (after.y - from.y) / 6))
            path.addCurve(to: to, control1: control1, control2: control2)
        }
        return path
    }
}

/// The training block as one flowing line, a week at a time. It rises with each day's planned
/// work and rests on the line on rest days, so the block's shape is the plan's real shape.
/// Finished sessions fill in as you go, and a missed day never breaks the line.
struct TrainingPathView: View {
    let days: [PathDay]
    let block: TrainingBlock
    let goal: TodayState.PrimaryGoal?
    /// The page margin, so the path can run edge to edge while its labels stay aligned.
    let margin: CGFloat
    let zoom: Namespace.ID

    @State private var selected: String?
    @State private var week: Int?
    @State private var drawn = false
    @State private var pulse = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var shownWeek: Int { week ?? block.week }
    private var todayIndex: Int { days.firstIndex(where: \.isToday) ?? 0 }
    private var shownSummary: BlockWeek? { block.weeks.first { $0.number == shownWeek } }
    private var selectedDay: PathDay? { days.first { $0.date == selected } }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            header
            GeometryReader { proxy in
                path(PathLayout(pageWidth: proxy.size.width))
            }
            .frame(height: PathLayout.height)
            .padding(.horizontal, -margin)
            footer
        }
        .onAppear {
            if week == nil { week = block.week }
            if reduceMotion {
                drawn = true
            } else {
                withAnimation(.easeOut(duration: 1.0)) { drawn = true }
            }
        }
        .onChange(of: week) { _, _ in
            withAnimation(.snappy(duration: 0.2)) { selected = nil }
        }
        .onChange(of: days.first(where: \.isToday)?.state) { old, new in
            guard new == "completed", old != new, !reduceMotion else { return }
            pulse = false
            withAnimation(.easeOut(duration: 1.0)) { pulse = true }
        }
        .sensoryFeedback(.selection, trigger: selected)
        .sensoryFeedback(.selection, trigger: week)
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Text("Week \(shownWeek) of \(block.of)").font(Typeface.headline).contentTransition(.numericText()).monospacedDigit()
            if shownSummary?.recovery == true {
                Text("Lighter").font(Typeface.caption).foregroundStyle(.ice)
            }
            Spacer(minLength: 0)
            if shownWeek != block.week {
                Button("This week") { withAnimation(reduceMotion ? nil : .smooth(duration: 0.45)) { week = block.week } }
                    .buttonStyle(.plain).font(Typeface.caption.weight(.semibold)).foregroundStyle(.ice)
            } else if let shownSummary, shownSummary.planned > 0 {
                Text("\(shownSummary.done) of \(shownSummary.planned) done").font(Typeface.caption).foregroundStyle(.inkMuted).monospacedDigit()
            }
        }
        .animation(reduceMotion ? nil : .snappy(duration: 0.25), value: shownWeek)
    }

    private func path(_ layout: PathLayout) -> some View {
        let points = days.enumerated().map { layout.point(index: $0.offset, height: $0.element.height) }
        let total = layout.pageWidth * CGFloat(block.of)
        // The line comes in along the rest line from off the edge, and leaves the same way.
        let line = [CGPoint(x: -layout.dayWidth, y: PathLayout.lineY)] + points + [CGPoint(x: total + layout.dayWidth, y: PathLayout.lineY)]
        let todayX = points.indices.contains(todayIndex) ? points[todayIndex].x : 0
        return ScrollView(.horizontal) {
            ZStack(alignment: .topLeading) {
                // One empty page per week: what the scrolling snaps to.
                HStack(spacing: 0) {
                    ForEach(1...max(1, block.of), id: \.self) { number in
                        Color.clear.frame(width: layout.pageWidth, height: PathLayout.height).id(number)
                    }
                }
                .scrollTargetLayout()

                PathCurve(points: line, lowest: PathLayout.lineY)
                    .stroke(Color.ice.opacity(0.3), style: StrokeStyle(lineWidth: 2.5, lineCap: .round, dash: [1, 7]))
                PathCurve(points: line, lowest: PathLayout.lineY)
                    .stroke(Color.ice, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                    .mask(alignment: .leading) {
                        Rectangle().frame(width: drawn ? todayX : 0)
                    }

                ForEach(Array(days.enumerated()), id: \.element.id) { index, day in
                    marker(day, at: points[index], layout: layout, order: index)
                    dayLabel(day, x: points[index].x)
                }
            }
            .frame(width: total, height: PathLayout.height, alignment: .topLeading)
        }
        .scrollIndicators(.hidden)
        .scrollTargetBehavior(.paging)
        .scrollPosition(id: $week, anchor: .leading)
    }

    private func marker(_ day: PathDay, at point: CGPoint, layout: PathLayout, order: Int) -> some View {
        Button {
            withAnimation(.snappy(duration: 0.2)) { selected = selected == day.id ? nil : day.id }
        } label: {
            PathMarker(day: day, isSelected: selected == day.id, pulse: day.isToday && pulse)
                .frame(width: layout.dayWidth, height: 60)
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .scaleEffect(drawn ? 1 : 0.4)
        .opacity(drawn ? 1 : 0)
        .animation(reduceMotion ? nil : .spring(duration: 0.5, bounce: 0.35).delay(0.1 + Double(order % 7) * 0.05), value: drawn)
        .position(point)
        .accessibilityLabel(day.dateLabel)
        .accessibilityValue([day.title, day.duration, day.statusLabel].compactMap { $0 }.joined(separator: ", "))
    }

    private func dayLabel(_ day: PathDay, x: CGFloat) -> some View {
        VStack(spacing: 1) {
            Text(day.letter)
            Text("\(day.number)").monospacedDigit()
        }
        .font(day.isToday ? Typeface.caption.weight(.bold) : Typeface.caption)
        .foregroundStyle(day.isToday ? Color.ink : Color.inkFaint)
        .position(x: x, y: PathLayout.lineY + 26)
        .accessibilityHidden(true)
    }

    /// The goal, until a day is tapped. Then that day: what it is, when, how long, and how it went.
    @ViewBuilder
    private var footer: some View {
        Group {
            if let day = selectedDay {
                if let session = day.session, let id = session.id {
                    NavigationLink(value: PlanSessionRoute(session: session, zoomID: "path-\(id)")) { dayRow(day, opens: true) }
                        .buttonStyle(.plain)
                        .zoomSource(id: "path-\(id)", in: zoom)
                } else if let activity = day.activityId {
                    NavigationLink(value: activity) { dayRow(day, opens: true) }.buttonStyle(.plain)
                } else {
                    dayRow(day, opens: false)
                }
            } else if let goal {
                HStack(spacing: Spacing.s) {
                    Circle().fill(SportColor.of(goal.sport)).frame(width: 8, height: 8).accessibilityHidden(true)
                    Text("Your goal").font(Typeface.callout).foregroundStyle(.inkMuted)
                    Text(goal.label).font(Typeface.label)
                    Spacer(minLength: 0)
                }
                .accessibilityElement(children: .combine)
            }
        }
        .frame(minHeight: 40, alignment: .leading)
        .transition(.opacity)
    }

    private func dayRow(_ day: PathDay, opens: Bool) -> some View {
        HStack(spacing: Spacing.s) {
            Circle().fill(day.sport.map(SportColor.of) ?? Color.white.opacity(0.3)).frame(width: 8, height: 8).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 1) {
                Text(day.title ?? day.statusLabel).font(Typeface.label)
                Text(([day.dateLabel, day.duration, day.title == nil ? nil : day.statusLabel] as [String?]).compactMap { $0 }.joined(separator: " · "))
                    .font(Typeface.caption).foregroundStyle(.inkMuted)
            }
            Spacer(minLength: 0)
            if opens {
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkFaint).accessibilityHidden(true)
            }
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// One day on the path. Filled when it's done, outlined when it's to come, a small grey dot
/// for rest, and a dashed ring for a session that didn't happen. Today is larger, with a soft glow.
private struct PathMarker: View {
    let day: PathDay
    let isSelected: Bool
    let pulse: Bool

    private static let midnight = Color(hex: 0x101A22)

    private var color: Color { day.sport.map(SportColor.of) ?? Color.ice }

    private var size: CGFloat {
        switch day.state {
        case "rest": day.isToday ? 14 : 7
        case "before_plan": day.isToday ? 14 : 5
        case "missed", "skipped": day.isToday ? 20 : 13
        default: day.isToday ? 22 : 15
        }
    }

    var body: some View {
        ZStack {
            if day.isToday {
                Circle().fill(color.opacity(0.42)).frame(width: size * 1.9, height: size * 1.9).blur(radius: 8)
            }
            if pulse {
                Circle().stroke(color, lineWidth: 2).frame(width: size, height: size).scaleEffect(2.6).opacity(0)
            }
            shape.frame(width: size, height: size)
            if isSelected {
                Circle().stroke(Color.white.opacity(0.9), lineWidth: 1.5).frame(width: size + 9, height: size + 9)
            }
        }
    }

    @ViewBuilder
    private var shape: some View {
        switch day.state {
        case "completed":
            Circle().fill(color)
        case "today", "upcoming":
            Circle().fill(Self.midnight).overlay(Circle().strokeBorder(color, lineWidth: day.isToday ? 3 : 2.2))
        case "missed", "skipped":
            Circle().fill(Self.midnight)
                .overlay(Circle().strokeBorder(Color.white.opacity(0.5), style: StrokeStyle(lineWidth: 1.5, dash: [2.5, 2.5])))
        case "rest":
            Circle().fill(day.isToday ? Color.white.opacity(0.75) : Color.white.opacity(0.24))
        default:
            Circle().fill(day.isToday ? Color.white.opacity(0.75) : Color.white.opacity(0.12))
        }
    }
}
