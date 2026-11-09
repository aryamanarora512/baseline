import SwiftUI

/// A run or ride at a glance, standing on a line: the baseline. Width is time, height
/// is how hard it should feel, and coral is only for what should feel hard. The line
/// draws first and the blocks rise out of it. Tap or hold and drag to read any block.
struct WorkoutShape: View {
    let segments: [PlanSegment]
    var height: CGFloat = 132
    /// Whether blocks can be read by touching them. Off for small previews.
    var isInteractive = true
    /// The block being read.
    @Binding var selected: Int?

    @State private var shown = false
    @State private var lineDrawn = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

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
                        .animation(reduceMotion ? nil : .spring(duration: 0.6, bounce: 0.25).delay(0.22 + Double(index) * 0.022), value: shown)
                        .animation(.snappy(duration: 0.14), value: selected)
                }
                Rectangle().fill(Color.white.opacity(0.42)).frame(height: 1)
                    .scaleEffect(x: lineDrawn ? 1 : 0, anchor: .leading)
                    .animation(reduceMotion ? nil : .easeOut(duration: 0.5), value: lineDrawn)
                    .offset(y: 1)
            }
            .frame(width: proxy.size.width, height: height, alignment: .bottomLeading)
            .contentShape(.rect)
            .gesture(isInteractive ? scrub(frames: frames) : nil)
            .simultaneousGesture(isInteractive ? SpatialTapGesture().onEnded { tap in
                let index = Self.index(at: tap.location.x, frames: frames)
                selected = selected == index ? nil : index
            } : nil)
        }
        .frame(height: height + 1)
        .onAppear {
            lineDrawn = true
            shown = true
        }
        .sensoryFeedback(.selection, trigger: selected)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Session structure")
        .accessibilityValue(segments.map { "\($0.label), \($0.minutes) minutes" }.joined(separator: ". "))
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

/// Under a workout's shape: where it starts, what it does, and how it ends. Reading a
/// block swaps that for the block's own details. Everything comes from the saved plan.
struct WorkoutLegend: View {
    let segments: [PlanSegment]
    var selected: Int?

    var body: some View {
        Group {
            if let selected, segments.indices.contains(selected) {
                let segment = segments[selected]
                HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                    Text(segment.label).font(Typeface.label)
                    Text("\(segment.minutes) min").font(Typeface.callout).monospacedDigit()
                    Text(segment.target ?? segment.cue).font(Typeface.callout).foregroundStyle(.inkMuted).lineLimit(1).minimumScaleFactor(0.8)
                    Spacer(minLength: 0)
                }
            } else {
                HStack(alignment: .firstTextBaseline) {
                    ForEach(Array(PlanSegment.legend(segments).enumerated()), id: \.offset) { index, label in
                        if index > 0 { Spacer(minLength: Spacing.xs) }
                        Text(label).font(Typeface.callout).foregroundStyle(.inkMuted).lineLimit(1).minimumScaleFactor(0.8)
                    }
                }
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
