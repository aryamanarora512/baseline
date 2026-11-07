import SwiftUI

/// A week standing on a line: seven days, one coloured block per session, taller for
/// longer. Blocks glide when their positions change, so a proposed change plays out in
/// front of you. On the Plan tab, hold a block and drag it to another day.
struct WeekBoard: View {
    struct Day: Identifiable, Equatable {
        var id: String
        var letter: String
        var number: String
        var isToday: Bool
        var blocked: Bool
    }

    struct Block: Identifiable, Equatable {
        var id: Int
        var day: Int
        var minutes: Int
        var sport: String
        var state: String
        var canMove = false
    }

    let days: [Day]
    let blocks: [Block]
    /// Sessions that a change touches. When set, everything else recedes.
    var highlighted: Set<Int> = []
    /// Where changed sessions used to be, as dashed outlines.
    var ghosts: [Block] = []
    /// The minutes the tallest block stands for. Fixed, so heights compare across before and after.
    var scaleMinutes: Int
    var height: CGFloat = 104
    var onDrop: ((Int, Int) -> Void)?

    @State private var draggingID: Int?
    @State private var dragX: CGFloat = 0
    @State private var targetDay: Int?

    private static let gap: CGFloat = 5
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private func blockHeight(_ minutes: Int) -> CGFloat {
        max(16, height * min(1, CGFloat(minutes) / CGFloat(max(1, scaleMinutes))))
    }

    var body: some View {
        VStack(spacing: Spacing.xs) {
            GeometryReader { proxy in
                let column = (proxy.size.width - Self.gap * 6) / 7
                ZStack(alignment: .topLeading) {
                    ForEach(Array(days.enumerated()), id: \.offset) { index, day in
                        columnBackground(day, index: index)
                            .frame(width: column, height: height)
                            .offset(x: CGFloat(index) * (column + Self.gap))
                    }
                    ForEach(ghosts) { ghost in
                        RoundedRectangle(cornerRadius: 7)
                            .strokeBorder(style: StrokeStyle(lineWidth: 1, dash: [3, 3]))
                            .foregroundStyle(Color.white.opacity(0.42))
                            .frame(width: column, height: blockHeight(ghost.minutes))
                            .offset(x: CGFloat(ghost.day) * (column + Self.gap), y: height - blockHeight(ghost.minutes))
                            .transition(.opacity)
                    }
                    ForEach(blocks) { block in
                        blockView(block, column: column)
                    }
                }
                .frame(width: proxy.size.width, height: height, alignment: .topLeading)
                .coordinateSpace(.named("board"))
            }
            .frame(height: height)
            Rectangle().fill(Color.white.opacity(0.42)).frame(height: 1)
            HStack(spacing: Self.gap) {
                ForEach(days) { day in
                    VStack(spacing: 1) {
                        Text(day.letter).font(Typeface.caption).foregroundStyle(day.isToday ? Color.ink : Color.inkMuted)
                        Text(day.number).font(Typeface.caption.weight(day.isToday ? .bold : .regular))
                            .foregroundStyle(day.isToday ? Color.ink : Color.inkMuted).monospacedDigit()
                    }
                    .frame(maxWidth: .infinity)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(accessibilityDay(day))
                }
            }
        }
        .sensoryFeedback(.selection, trigger: targetDay)
        .sensoryFeedback(.impact(weight: .medium), trigger: draggingID) { old, new in old == nil && new != nil }
    }

    private func accessibilityDay(_ day: Day) -> String {
        let index = days.firstIndex(of: day) ?? 0
        let sessions = blocks.filter { $0.day == index }
        let detail = day.blocked ? "Unavailable" : sessions.isEmpty ? "Rest" : sessions.map { "\($0.sport), \($0.minutes) minutes" }.joined(separator: ", ")
        return "\(day.letter) \(day.number): \(detail)"
    }

    @ViewBuilder
    private func columnBackground(_ day: Day, index: Int) -> some View {
        if day.blocked {
            RoundedRectangle(cornerRadius: 7)
                .fill(Color.white.opacity(0.05))
                .overlay { Image(systemName: "xmark").font(.system(size: 11, weight: .semibold)).foregroundStyle(.inkFaint).accessibilityHidden(true) }
        } else if targetDay == index {
            RoundedRectangle(cornerRadius: 7).fill(Color.white.opacity(0.12))
        } else {
            Color.clear
        }
    }

    private func opacity(_ block: Block) -> Double {
        if block.state == "missed" || block.state == "skipped" { return 0.25 }
        if !highlighted.isEmpty && !highlighted.contains(block.id) { return 0.38 }
        return 1
    }

    private func blockView(_ block: Block, column: CGFloat) -> some View {
        let tall = blockHeight(block.minutes)
        let isDragged = draggingID == block.id
        let x = CGFloat(block.day) * (column + Self.gap)
        return RoundedRectangle(cornerRadius: 7)
            .fill(SportColor.of(block.sport))
            .overlay {
                if block.state == "completed" {
                    Image(systemName: "checkmark").font(.system(size: 11, weight: .bold)).foregroundStyle(Color.onCream)
                } else if tall >= 30 {
                    Text("\(block.minutes)")
                        .font(.custom(Typeface.family, size: 11, relativeTo: .caption2).weight(.semibold))
                        .foregroundStyle(Color.onCream)
                        .monospacedDigit()
                        .contentTransition(.numericText())
                }
            }
            .overlay {
                if highlighted.contains(block.id) {
                    RoundedRectangle(cornerRadius: 7).stroke(Color.white.opacity(0.9), lineWidth: 1.5)
                }
            }
            .frame(width: column, height: tall)
            .opacity(opacity(block))
            .scaleEffect(isDragged ? 1.08 : 1)
            .shadow(color: .black.opacity(isDragged ? 0.45 : 0), radius: 10, y: 6)
            .offset(x: isDragged ? dragX - column / 2 : x, y: height - tall)
            .zIndex(isDragged ? 2 : 1)
            .gesture(block.canMove && onDrop != nil ? drag(block, column: column) : nil)
            .animation(reduceMotion ? nil : .spring(duration: 0.85, bounce: 0.22), value: block)
            .animation(.snappy(duration: 0.18), value: isDragged)
            .accessibilityHidden(true)
    }

    /// Hold, then drag, so plain swipes still scroll the page.
    private func drag(_ block: Block, column: CGFloat) -> some Gesture {
        LongPressGesture(minimumDuration: 0.22)
            .sequenced(before: DragGesture(minimumDistance: 0, coordinateSpace: .named("board")))
            .onChanged { value in
                if case .first(true) = value {
                    draggingID = block.id
                    dragX = CGFloat(block.day) * (column + Self.gap) + column / 2
                }
                if case .second(true, let dragValue?) = value {
                    draggingID = block.id
                    dragX = dragValue.location.x
                    let day = min(days.count - 1, max(0, Int(dragValue.location.x / (column + Self.gap))))
                    targetDay = day == block.day ? nil : day
                }
            }
            .onEnded { _ in
                let target = targetDay
                withAnimation(.spring(duration: 0.35, bounce: 0.2)) {
                    draggingID = nil
                    targetDay = nil
                }
                if let target { onDrop?(block.id, target) }
            }
    }
}

extension WeekBoard.Day {
    init(_ day: PlanWeekState.Day) {
        self.init(id: day.date, letter: String(day.name.prefix(1)), number: day.dayNumber, isToday: day.isToday, blocked: day.blocked)
    }

    init(_ day: CoachProposal.Day) {
        self.init(id: day.date, letter: day.letter, number: String(day.number), isToday: day.isToday, blocked: day.blocked)
    }
}

/// A proposed change. It shows the week as it is, then the blocks move to where they'd
/// go. Nothing is saved until Approve, and an approved change can be undone.
struct ProposalView: View {
    @Environment(Session.self) private var session
    let proposal: CoachProposal
    /// They said no, so whoever opened this can close it.
    var onDecline: () -> Void = {}

    private enum Outcome: Equatable { case waiting, approved, declined, undone }

    @State private var showsAfter = false
    @State private var comparing = false
    @State private var outcome = Outcome.waiting
    @State private var busy = false
    @State private var problem: String?
    @State private var approvals = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var days: [WeekBoard.Day] { proposal.days.map(WeekBoard.Day.init) }

    private func blocks(_ sessions: [CoachProposal.BoardSession]) -> [WeekBoard.Block] {
        sessions.compactMap { item in
            proposal.days.firstIndex { $0.date == item.date }.map {
                WeekBoard.Block(id: item.id, day: $0, minutes: item.minutes, sport: item.sport, state: item.state)
            }
        }
    }

    private var scale: Int { max(60, (proposal.before + proposal.after).map(\.minutes).max() ?? 60) }

    private var isShowingAfter: Bool { outcome != .undone && showsAfter && !comparing }

    private var ghosts: [WeekBoard.Block] {
        guard isShowingAfter else { return [] }
        let after = Dictionary(uniqueKeysWithValues: proposal.after.map { ($0.id, $0) })
        return blocks(proposal.before.filter { after[$0.id]?.date != $0.date })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            WeekBoard(days: days, blocks: isShowingAfter ? blocks(proposal.after) : blocks(proposal.before),
                      highlighted: isShowingAfter ? Set(proposal.changes.map(\.sessionId)) : [],
                      ghosts: ghosts, scaleMinutes: scale)

            Text(proposal.explanation).font(Typeface.body).fixedSize(horizontal: false, vertical: true)

            VStack(alignment: .leading, spacing: 0) {
                ForEach(proposal.changes) { line in
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                        Text(line.tag.uppercased()).font(Typeface.caption).tracking(1).foregroundStyle(.ice)
                            .frame(minWidth: 64, alignment: .leading)
                        Text(line.title).font(Typeface.callout)
                        Spacer(minLength: Spacing.xs)
                        Text(line.detail).font(Typeface.callout).foregroundStyle(.inkMuted).monospacedDigit()
                    }
                    .padding(.vertical, Spacing.s)
                    .overlay(alignment: .bottom) { Rectangle().fill(.hairline).frame(height: 1) }
                    .accessibilityElement(children: .combine)
                }
                if proposal.unchanged > 0 {
                    Text(proposal.unchanged == 1 ? "1 other session stays as it is." : "\(proposal.unchanged) other sessions stay as they are.")
                        .font(Typeface.callout).foregroundStyle(.inkMuted).padding(.top, Spacing.s)
                }
            }

            FormAlert(message: problem)
            actions
        }
        .task {
            if reduceMotion {
                showsAfter = true
            } else {
                try? await Task.sleep(for: .milliseconds(750))
                withAnimation(.spring(duration: 0.85, bounce: 0.22)) { showsAfter = true }
            }
        }
        .sensoryFeedback(.impact(weight: .light), trigger: showsAfter)
        .sensoryFeedback(.success, trigger: approvals)
    }

    @ViewBuilder
    private var actions: some View {
        switch outcome {
        case .waiting:
            HStack(spacing: Spacing.s) {
                Image(systemName: "hand.tap").accessibilityHidden(true)
                Text(comparing ? "This is your week now" : "Hold to compare")
            }
            .font(Typeface.callout).foregroundStyle(.inkMuted)
            .frame(minHeight: 36)
            .contentShape(.rect)
            .onLongPressGesture(minimumDuration: 30, pressing: { pressing in
                withAnimation(.spring(duration: 0.5, bounce: 0.2)) { comparing = pressing }
            }, perform: {})
            .accessibilityHidden(true)
            Button(busy ? "Saving…" : "Approve") { Task { await approve() } }.buttonStyle(.primary).disabled(busy)
            Button("Not now") { Task { await decline() } }.buttonStyle(.quiet).disabled(busy)
        case .approved:
            HStack {
                Label("Changed", systemImage: "checkmark.circle.fill").font(Typeface.label).foregroundStyle(.ice)
                Spacer()
                Button("Undo") { Task { await undo() } }.buttonStyle(.plain).font(Typeface.label).disabled(busy)
            }
            .frame(minHeight: Metrics.touch)
        case .declined:
            Text("Nothing changed.").font(Typeface.callout).foregroundStyle(.inkMuted)
        case .undone:
            Text("Back as it was.").font(Typeface.callout).foregroundStyle(.inkMuted)
        }
    }

    private func perform(_ action: () async throws -> Void) async {
        busy = true
        problem = nil
        do {
            try await action()
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
        busy = false
    }

    private func approve() async {
        await perform {
            _ = try await session.approveProposal(id: proposal.id)
            outcome = .approved
            approvals += 1
        }
    }

    private func decline() async {
        await perform {
            try await session.declineProposal(id: proposal.id)
            outcome = .declined
            onDecline()
        }
    }

    private func undo() async {
        await perform {
            _ = try await session.undoProposal(id: proposal.id)
            withAnimation(.spring(duration: 0.85, bounce: 0.22)) { outcome = .undone }
        }
    }
}
