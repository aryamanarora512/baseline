import SwiftUI

/// A run or ride at a glance, standing on a line: the baseline. Width is time, height
/// is how hard it should feel, and coral is only for what should feel hard. The line
/// draws first and the blocks rise out of it. Tap, hover, or hold and drag to read any
/// block: a callout above it says how long it lasts, what to aim for, and how it should feel.
struct WorkoutShape: View {
    let segments: [PlanSegment]
    var height: CGFloat = 132
    /// Whether blocks can be read by touching them. Off for small previews.
    var isInteractive = true
    /// The block being read.
    @Binding var selected: Int?

    @State private var shown = false
    @State private var lineDrawn = false
    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let calloutWidth: CGFloat = 220

    init(segments: [PlanSegment], height: CGFloat = 132, isInteractive: Bool = true, selected: Binding<Int?> = .constant(nil)) {
        self.segments = segments
        self.height = height
        self.isInteractive = isInteractive
        _selected = selected
    }

    private static func heightShare(effort: Int) -> CGFloat {
        switch effort {
        case ...1: 0.36
        case 2: 0.46
        case 3: 0.78
        case 4: 0.92
        default: 1
        }
    }

    /// Ice blue for controlled work, coral only for what should feel hard.
    static func color(effort: Int) -> Color {
        switch effort {
        case 3...: .chartLine
        case 2: .ice
        default: Color(hex: 0x6F90AA)  // solid, so the night sky doesn't show through
        }
    }

    var body: some View {
        GeometryReader { proxy in
            let frames = Self.blockFrames(segments: segments, width: proxy.size.width)
            ZStack(alignment: .bottomLeading) {
                ForEach(Array(segments.enumerated()), id: \.offset) { index, segment in
                    let frame = frames[index]
                    let radius = min(height < 60 ? 3 : 9, frame.width / 2)
                    UnevenRoundedRectangle(topLeadingRadius: radius, bottomLeadingRadius: 2, bottomTrailingRadius: 2, topTrailingRadius: radius)
                        .fill(Self.color(effort: segment.effort))
                        .frame(width: frame.width, height: shown ? height * Self.heightShare(effort: segment.effort) : 0, alignment: .bottom)
                        .opacity(selected == nil || selected == index ? 1 : 0.32)
                        .offset(x: frame.minX)
                        .animation(reduceMotion ? nil : Motion.entrance.delay(0.2 + Double(index) * 0.022), value: shown)
                        .animation(Motion.quick, value: selected)
                }
                Rectangle().fill(Color.white.opacity(0.42)).frame(height: 1)
                    .scaleEffect(x: lineDrawn ? 1 : 0, anchor: .leading)
                    .animation(reduceMotion ? nil : .easeOut(duration: 0.5), value: lineDrawn)
                    .offset(y: 1)
                callout(frames: frames, width: proxy.size.width)
            }
            .frame(width: proxy.size.width, height: height, alignment: .bottomLeading)
            .contentShape(.rect)
            .gesture(isInteractive ? scrub(frames: frames) : nil)
            .simultaneousGesture(isInteractive ? SpatialTapGesture().onEnded { tap in
                guard tap.location.y >= 0 else { return }  // on the callout, which closes itself
                let index = Self.index(at: tap.location.x, frames: frames)
                selected = selected == index && !hovering ? nil : index
            } : nil)
            .onContinuousHover { phase in
                guard isInteractive else { return }
                switch phase {
                case .active(let point):
                    hovering = true
                    let index = Self.index(at: point.x, frames: frames)
                    if selected != index { selected = index }
                case .ended:
                    hovering = false
                    selected = nil
                }
            }
        }
        .frame(height: height + 1)
        .anchorPreference(key: WorkoutShapeBounds.self, value: .bounds) { isInteractive ? [$0] : [] }
        .onAppear {
            lineDrawn = true
            shown = true
        }
        .sensoryFeedback(.selection, trigger: selected)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Session structure")
        .accessibilityValue(segments.map(Self.spoken).joined(separator: ". "))
    }

    /// The selected block's details, above it. Kept inside the shape's width, with its
    /// arrow still pointing at the block.
    @ViewBuilder
    private func callout(frames: [CGRect], width: CGFloat) -> some View {
        ZStack(alignment: .bottomLeading) {
            if isInteractive, let index = selected, segments.indices.contains(index), frames.indices.contains(index) {
                let frame = frames[index]
                let calloutWidth = min(Self.calloutWidth, width)
                let x = min(max(0, frame.midX - calloutWidth / 2), max(0, width - calloutWidth))
                BlockCallout(segment: segments[index], position: Self.position(of: index, in: segments), arrowX: frame.midX - x)
                    .frame(width: calloutWidth, alignment: .leading)
                    .offset(x: x, y: -(height * Self.heightShare(effort: segments[index].effort) + 4))
                    .onTapGesture { selected = nil }
                    .transition(.opacity.combined(with: .scale(scale: 0.94, anchor: .bottom)))
            }
        }
        .animation(reduceMotion ? nil : Motion.quick, value: selected)
    }

    /// "2 of 4" for a block that repeats, such as the second of four tempo blocks.
    static func position(of index: Int, in segments: [PlanSegment]) -> (Int, Int)? {
        let label = segments[index].label
        let same = segments.indices.filter { segments[$0].label == label }
        guard same.count > 1, let place = same.firstIndex(of: index) else { return nil }
        return (place + 1, same.count)
    }

    static func amount(_ segment: PlanSegment) -> String {
        segment.target.map { "\(segment.minutes) min at \($0)" } ?? "\(segment.minutes) min"
    }

    private static func spoken(_ segment: PlanSegment) -> String {
        let target = segment.target.map { ", \($0.replacingOccurrences(of: "–", with: " to ").replacingOccurrences(of: " W", with: " watts"))" } ?? ""
        return "\(segment.label), \(segment.minutes) minutes\(target)"
    }

    /// Hold, then drag. Holding first leaves plain swipes to the page's scrolling.
    private func scrub(frames: [CGRect]) -> some Gesture {
        LongPressGesture(minimumDuration: 0.15)
            .sequenced(before: DragGesture(minimumDistance: 0))
            .onChanged { value in
                if case .second(true, let drag?) = value {
                    let index = Self.index(at: drag.location.x, frames: frames)
                    if selected != index { selected = index }
                }
            }
    }

    static func blockFrames(segments: [PlanSegment], width: CGFloat) -> [CGRect] {
        let gap: CGFloat = segments.count > 12 ? 2 : 3
        let total = CGFloat(max(1, segments.reduce(0) { $0 + $1.minutes }))
        let usable = max(0, width - gap * CGFloat(max(0, segments.count - 1)))
        var x: CGFloat = 0
        return segments.map { segment in
            let block = usable * CGFloat(segment.minutes) / total
            defer { x += block + gap }
            return CGRect(x: x, y: 0, width: block, height: 0)
        }
    }

    private static func index(at x: CGFloat, frames: [CGRect]) -> Int {
        frames.firstIndex { x <= $0.maxX + 1 } ?? max(0, frames.count - 1)
    }
}

/// One block, read by touching it: what it is, how long, the watts to hold when the plan
/// has them, and how it should feel. Everything comes from the saved plan.
private struct BlockCallout: View {
    let segment: PlanSegment
    /// "2 of 4" when the block repeats.
    let position: (Int, Int)?
    /// Where the block is, from the callout's leading edge.
    let arrowX: CGFloat

    private static let fill = Color(hex: 0x1F2833)

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                Circle().fill(WorkoutShape.color(effort: segment.effort)).frame(width: 8, height: 8)
                    .alignmentGuide(.firstTextBaseline) { $0[.bottom] - 1 }
                Text(segment.label).font(Typeface.label).lineLimit(1)
                Spacer(minLength: 0)
                if let position {
                    Text("\(position.0) of \(position.1)").font(Typeface.caption).foregroundStyle(.inkMuted).monospacedDigit()
                }
            }
            Text(WorkoutShape.amount(segment)).font(Typeface.body).monospacedDigit().lineLimit(1).minimumScaleFactor(0.8)
            Text(segment.cue).font(Typeface.caption).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, Spacing.m)
        .padding(.top, Spacing.m)
        .padding(.bottom, Spacing.m + CalloutShape.arrowHeight)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            ZStack {
                CalloutShape(arrowX: arrowX).fill(Self.fill)
                CalloutShape(arrowX: arrowX).stroke(Color.rule, lineWidth: 1)
            }
            .shadow(color: .black.opacity(0.35), radius: 10, y: 4)
        }
        .contentShape(CalloutShape(arrowX: arrowX))
        .accessibilityHidden(true)  // the shape reads every block aloud already
    }

}

/// Where each readable workout shape is, so a tap anywhere else can close its callout.
struct WorkoutShapeBounds: PreferenceKey {
    static let defaultValue: [Anchor<CGRect>] = []
    static func reduce(value: inout [Anchor<CGRect>], nextValue: () -> [Anchor<CGRect>]) {
        value.append(contentsOf: nextValue())
    }
}

extension View {
    /// While a block's callout is open, a tap anywhere else in this view closes it. Taps on
    /// a workout shape still reach the shape, so moving to another block is one tap, and
    /// scrolling still scrolls.
    func closesWorkoutCallouts(isOpen: Bool, close: @escaping () -> Void) -> some View {
        overlayPreferenceValue(WorkoutShapeBounds.self) { anchors in
            if isOpen {
                GeometryReader { proxy in
                    Color.clear
                        .contentShape(OutsideOf(holes: anchors.map { proxy[$0] }), eoFill: true)
                        .onTapGesture(perform: close)
                }
                .accessibilityHidden(true)
            }
        }
    }
}

/// Everything except the holes.
private struct OutsideOf: Shape {
    let holes: [CGRect]

    func path(in rect: CGRect) -> Path {
        var path = Path(rect)
        for hole in holes { path.addRect(hole) }
        return path
    }
}

/// A rounded box with a small arrow under it, pointing down at what it describes.
private struct CalloutShape: Shape {
    static let arrowHeight: CGFloat = 7
    var arrowX: CGFloat
    var radius: CGFloat = 12
    var arrowWidth: CGFloat = 14

    var animatableData: CGFloat {
        get { arrowX }
        set { arrowX = newValue }
    }

    func path(in rect: CGRect) -> Path {
        let box = CGRect(x: rect.minX, y: rect.minY, width: rect.width, height: rect.height - Self.arrowHeight)
        let r = min(radius, box.height / 2, box.width / 2)
        let tip = min(max(rect.minX + arrowX, box.minX + r + arrowWidth / 2), box.maxX - r - arrowWidth / 2)
        var path = Path()
        path.move(to: CGPoint(x: box.minX + r, y: box.minY))
        path.addArc(tangent1End: CGPoint(x: box.maxX, y: box.minY), tangent2End: CGPoint(x: box.maxX, y: box.maxY), radius: r)
        path.addArc(tangent1End: CGPoint(x: box.maxX, y: box.maxY), tangent2End: CGPoint(x: box.minX, y: box.maxY), radius: r)
        path.addLine(to: CGPoint(x: tip + arrowWidth / 2, y: box.maxY))
        path.addLine(to: CGPoint(x: tip, y: box.maxY + Self.arrowHeight))
        path.addLine(to: CGPoint(x: tip - arrowWidth / 2, y: box.maxY))
        path.addArc(tangent1End: CGPoint(x: box.minX, y: box.maxY), tangent2End: CGPoint(x: box.minX, y: box.minY), radius: r)
        path.addArc(tangent1End: CGPoint(x: box.minX, y: box.minY), tangent2End: CGPoint(x: box.maxX, y: box.minY), radius: r)
        path.closeSubpath()
        return path
    }
}

/// Under a workout's shape: where it starts, what it does, and how it ends. A block's own
/// details show in a callout above it when it's touched. Everything comes from the saved plan.
struct WorkoutLegend: View {
    let segments: [PlanSegment]

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            ForEach(Array(PlanSegment.legend(segments).enumerated()), id: \.offset) { index, label in
                if index > 0 { Spacer(minLength: Spacing.xs) }
                Text(label).font(Typeface.callout).foregroundStyle(.inkMuted).lineLimit(1).minimumScaleFactor(0.8)
            }
        }
        .frame(minHeight: 22)
    }
}

/// The lifting equivalent of `WorkoutShape`: each exercise, its sets, and the numbers to aim for.
struct LiftList: View {
    let exercises: [PlanExercise]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(exercises) { exercise in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                    Text(exercise.target ?? exercise.name).font(Typeface.body).monospacedDigit()
                    Spacer(minLength: Spacing.s)
                    Text("\(exercise.sets) × \(exercise.reps)").font(Typeface.callout).foregroundStyle(.inkMuted).monospacedDigit()
                }
                .padding(.vertical, Spacing.s)
                .accessibilityElement(children: .combine)
            }
        }
    }
}

/// A lifting session in miniature: one bar for each set, grouped by exercise.
struct LiftBars: View {
    let exercises: [PlanExercise]
    var height: CGFloat = 34

    var body: some View {
        HStack(alignment: .bottom, spacing: Spacing.s) {
            ForEach(exercises) { exercise in
                HStack(spacing: 3) {
                    ForEach(0..<max(1, exercise.sets), id: \.self) { _ in
                        RoundedRectangle(cornerRadius: 3).fill(SportColor.of("strength")).frame(maxWidth: 16)
                    }
                }
            }
            Spacer(minLength: 0)
        }
        .frame(height: height)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Session structure")
        .accessibilityValue(exercises.map { "\($0.name), \($0.sets) sets" }.joined(separator: ". "))
    }
}
