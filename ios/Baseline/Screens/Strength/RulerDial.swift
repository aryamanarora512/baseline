import SwiftUI

/// A horizontal ruler you drag to pick a number. The ruler follows your finger,
/// the value snaps to every step with a light haptic, like a detented knob, and
/// a flick carries on before settling. VoiceOver users swipe up or down to
/// adjust it one step at a time.
///
/// The ruler is drawn from the value (the centre is always `position`), so what
/// sits under the marker can never disagree with the number above it.
struct RulerDial: View {
    let label: String
    @Binding var value: Double
    let scale: DialScale
    /// What VoiceOver reads for the current value, e.g. "135 pounds".
    let spoken: (Double) -> String

    /// Where the ruler is drawn: follows the finger continuously, then settles on `value`.
    @State private var position: Double
    @State private var dragStart: Double?

    init(label: String, value: Binding<Double>, scale: DialScale, spoken: @escaping (Double) -> String) {
        self.label = label
        _value = value
        self.scale = scale
        self.spoken = spoken
        _position = State(initialValue: value.wrappedValue)
    }

    var body: some View {
        RulerTicks(position: position, scale: scale)
            .frame(maxWidth: .infinity)
            .frame(height: 78)
            .contentShape(.rect)
            .gesture(drag)
            .mask(
                LinearGradient(stops: [.init(color: .clear, location: 0), .init(color: .black, location: 0.22),
                                       .init(color: .black, location: 0.78), .init(color: .clear, location: 1)],
                               startPoint: .leading, endPoint: .trailing)
            )
            .overlay(alignment: .top) {
                VStack(spacing: 0) {
                    Image(systemName: "arrowtriangle.down.fill").font(.system(size: 10))
                    Capsule().frame(width: 3, height: 44)
                }
                .foregroundStyle(Color.chartLine)
                .offset(y: -2)
                .allowsHitTesting(false)
            }
            .onChange(of: value) { _, new in
                // −/+ buttons and VoiceOver move the value; the ruler glides to it.
                if dragStart == nil && new != position {
                    withAnimation(.snappy(duration: 0.25)) { position = new }
                }
            }
            .sensoryFeedback(.selection, trigger: value)
            .accessibilityElement()
            .accessibilityLabel(label)
            .accessibilityValue(spoken(value))
            .accessibilityAdjustableAction { direction in
                switch direction {
                case .increment: value = scale.clamp(value + scale.step)
                case .decrement: value = scale.clamp(value - scale.step)
                @unknown default: break
                }
            }
    }

    private var drag: some Gesture {
        DragGesture(minimumDistance: 2)
            .onChanged { gesture in
                let start = dragStart ?? position
                if dragStart == nil { dragStart = start }
                let raw = start - Double(gesture.translation.width / scale.spacing) * scale.step
                position = min(max(raw, scale.lower), scale.upper)
                let snapped = scale.clamp(raw)
                if snapped != value { value = snapped }
            }
            .onEnded { gesture in
                let start = dragStart ?? position
                dragStart = nil
                // A flick keeps going a little, then lands exactly on a step.
                let target = scale.clamp(start - Double(gesture.predictedEndTranslation.width / scale.spacing) * scale.step)
                withAnimation(.spring(response: 0.4, dampingFraction: 0.9)) {
                    position = target
                    value = target
                }
            }
    }
}

/// The ticks and labels around `position`, drawn in one Canvas. Animatable, so
/// a change of position glides instead of jumping.
private struct RulerTicks: View, Animatable {
    var position: Double
    let scale: DialScale

    var animatableData: Double {
        get { position }
        set { position = newValue }
    }

    var body: some View {
        Canvas { context, size in
            let current = (position - scale.lower) / scale.step  // fractional tick index at the centre
            let reach = Int((size.width / 2 / scale.spacing).rounded(.up)) + 1
            let first = max(0, Int(current.rounded(.down)) - reach)
            let last = min(scale.count - 1, Int(current.rounded(.up)) + reach)
            guard first <= last else { return }
            for i in first...last {
                let x = size.width / 2 + CGFloat(Double(i) - current) * scale.spacing
                let major = scale.isLabelled(i)
                let mid = !major && scale.isMid(i)
                let width: CGFloat = major ? 2 : 1.2
                let height: CGFloat = major ? 34 : mid ? 24 : 16
                context.fill(
                    Path(roundedRect: CGRect(x: x - width / 2, y: 12, width: width, height: height), cornerRadius: width / 2),
                    with: .color(Color.ink.opacity(major ? 0.95 : mid ? 0.7 : 0.4))
                )
                if major {
                    context.draw(
                        Text(scale.tickLabel(scale.value(at: i))).font(Typeface.caption).foregroundStyle(Color.inkMuted),
                        at: CGPoint(x: x, y: size.height - 9), anchor: .center
                    )
                }
            }
        }
        .accessibilityHidden(true)
    }
}

/// The values a dial can land on: `lower`, `lower + step`, … up to `upper`.
struct DialScale: Equatable {
    var lower: Double
    var upper: Double
    var step: Double
    /// A long, labelled tick every `labelEvery` steps and a medium one every `midEvery`.
    var labelEvery: Int
    var midEvery: Int
    var spacing: CGFloat = 10

    var count: Int { Int(((upper - lower) / step).rounded()) + 1 }

    func index(for value: Double) -> Int {
        max(0, min(count - 1, Int(((value - lower) / step).rounded())))
    }

    func value(at index: Int) -> Double { lower + Double(index) * step }

    /// Ticks are classed by value, not position, so a scale starting at 1 is still labelled 5, 10, 15.
    func isLabelled(_ index: Int) -> Bool { Self.isMultiple(value(at: index), of: step * Double(labelEvery)) }
    func isMid(_ index: Int) -> Bool { Self.isMultiple(value(at: index), of: step * Double(midEvery)) }

    private static func isMultiple(_ value: Double, of unit: Double) -> Bool {
        abs(value / unit - (value / unit).rounded()) < 1e-6
    }

    /// The nearest value on the scale.
    func clamp(_ value: Double) -> Double { self.value(at: index(for: value)) }

    func tickLabel(_ value: Double) -> String {
        value.formatted(.number.precision(.fractionLength(0...1)))
    }

    /// Plates come in 2.5 lb and 1.25 kg pairs, so loads move in 2.5 lb or 0.5 kg steps.
    static func weight(_ unit: WeightUnit, bodyweight: Bool) -> DialScale {
        switch unit {
        case .lb: DialScale(lower: 0, upper: bodyweight ? 300 : 1000, step: 2.5, labelEvery: 10, midEvery: 2)
        case .kg: DialScale(lower: 0, upper: bodyweight ? 150 : 450, step: 0.5, labelEvery: 20, midEvery: 10, spacing: 8)
        }
    }

    static let reps = DialScale(lower: 1, upper: 50, step: 1, labelEvery: 5, midEvery: 5, spacing: 22)
}
