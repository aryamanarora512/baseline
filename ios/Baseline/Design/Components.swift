import SwiftUI

/// "Baseline" with a small "Prototype" label, shown wherever the app introduces itself.
struct Wordmark: View {
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Text("Baseline").font(Typeface.title2)
            Text("Prototype").font(Typeface.caption).foregroundStyle(.inkMuted)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Baseline, prototype")
    }
}

/// A short section label, in sentence case. Use one only when it says something the
/// content under it doesn't.
struct Eyebrow: View {
    let text: String
    init(_ text: String) { self.text = text }

    var body: some View {
        Text(text)
            .font(Typeface.label)
            .foregroundStyle(.inkMuted)
            .accessibilityAddTraits(.isHeader)
    }
}

struct Rule: View {
    var body: some View {
        Rectangle().fill(.rule).frame(height: 1).accessibilityHidden(true)
    }
}

/// A labelled input with an optional hint and server or local errors underneath.
struct LabeledField<Field: View>: View {
    let label: String
    var hint: String?
    var errors: [String] = []
    @ViewBuilder let field: () -> Field

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(label).font(Typeface.label)
                .accessibilityHidden(true)  // the field itself carries this label
            if let hint {
                Text(hint).font(Typeface.callout).foregroundStyle(.inkMuted)
                    .accessibilityHidden(true)
            }
            field()
                .font(Typeface.body)
                .padding(.horizontal, Spacing.m)
                .frame(minHeight: Metrics.touch)
                .background(.surface, in: .rect(cornerRadius: Metrics.radius))
                .overlay(
                    RoundedRectangle(cornerRadius: Metrics.radius)
                        .stroke(errors.isEmpty ? Color.inkFaint : Color.danger, lineWidth: errors.isEmpty ? 1 : 2)
                )
                .accessibilityLabel(label)
                .accessibilityHint(([hint].compactMap { $0 } + errors.map { "Error: \($0)" }).joined(separator: " "))
            ForEach(errors, id: \.self) { error in
                FieldError(text: error)
            }
        }
    }
}

struct FieldError: View {
    let text: String

    var body: some View {
        Text("\(Text("Error: ").bold())\(text)")
            .font(Typeface.callout)
            .foregroundStyle(.danger)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// A form-level message, announced to VoiceOver when it appears.
struct FormAlert: View {
    enum Tone { case error, info }
    let message: String?
    var tone: Tone = .error

    var body: some View {
        if let message, !message.isEmpty {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                Image(systemName: tone == .error ? "exclamationmark.circle.fill" : "info.circle.fill")
                    .foregroundStyle(tone == .error ? Color.danger : Color.info)
                    .accessibilityHidden(true)
                Text(message)
                    .font(Typeface.callout)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, Spacing.l)
            .padding(.vertical, Spacing.m)
            .background(.surface, in: .rect(cornerRadius: Metrics.cardRadius))
            .accessibilityElement(children: .combine)
            .onAppear { AccessibilityNotification.Announcement(message).post() }
            .onChange(of: message) { _, new in AccessibilityNotification.Announcement(new).post() }
        }
    }
}

/// Two or three mutually exclusive options drawn as a segmented row.
struct ChoiceGroup<Value: Hashable>: View {
    let label: String
    @Binding var selection: Value
    let options: [(Value, String)]

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(label).font(Typeface.label).accessibilityHidden(true)
            HStack(spacing: 0) {
                ForEach(Array(options.enumerated()), id: \.offset) { index, option in
                    let selected = option.0 == selection
                    Button { selection = option.0 } label: {
                        Text(option.1)
                            .font(Typeface.body)
                            .foregroundStyle(selected ? Color.onCream : Color.ink)
                            .padding(.horizontal, Spacing.m)
                            .frame(minWidth: 104, minHeight: Metrics.touch)
                            .background(selected ? Color.cream : Color.surface)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("\(label): \(option.1)")
                    .accessibilityAddTraits(selected ? .isSelected : [])
                    if index < options.count - 1 {
                        Rectangle().fill(.inkFaint).frame(width: 1, height: Metrics.touch)
                    }
                }
            }
            .clipShape(.rect(cornerRadius: Metrics.radius))
            .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.inkFaint, lineWidth: 1))
        }
    }
}

/// Square checkbox for multi-select rows. Keeps the system switch semantics for VoiceOver.
struct CheckboxToggleStyle: ToggleStyle {
    func makeBody(configuration: Configuration) -> some View {
        Button { configuration.isOn.toggle() } label: {
            HStack(spacing: Spacing.m) {
                Image(systemName: configuration.isOn ? "checkmark.square.fill" : "square")
                    .font(.system(size: 22, weight: .light))
                    .foregroundStyle(.ink)
                    .accessibilityHidden(true)
                configuration.label
                Spacer(minLength: 0)
            }
            .frame(minHeight: 56)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(configuration.isOn ? .isSelected : [])
    }
}

/// An honest placeholder for a screen that has no data yet.
struct EmptyStateCard<Actions: View>: View {
    var sport: SportView?
    let title: String
    let message: String
    @ViewBuilder var actions: () -> Actions

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            if let sport {
                SportIcon(sport: sport, size: 44)
            }
            Text(title).font(Typeface.title2).accessibilityAddTraits(.isHeader)
            Text(message).font(Typeface.body).foregroundStyle(.inkMuted)
                .fixedSize(horizontal: false, vertical: true)
            actions().padding(.top, Spacing.s)
        }
        .card()
    }
}

extension View {
    /// Translucent card: the style of the selected-week panel. The fill sets it apart from
    /// the sky, so it needs no outline.
    func card(padding: CGFloat = Spacing.xl) -> some View {
        self
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(.surface, in: .rect(cornerRadius: Metrics.cardRadius))
    }
}

/// Lays children out left to right, wrapping onto new lines as needed (used for metric chips).
///
/// Sizing and placement wrap by the same rule against the same proposed width. If
/// placement wrapped against its bounds instead, which can be a fraction of a point
/// narrower than the width sizing reported, the last chip on a row could drop onto
/// a line sizing never reserved and overlap whatever follows.
struct FlowLayout: Layout {
    var spacing: CGFloat = Spacing.s
    /// Each row centred, for answers under a centred question.
    var centered = false

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        var x: CGFloat = 0, y: CGFloat = 0, rowHeight: CGFloat = 0, widest: CGFloat = 0
        for view in subviews {
            let size = view.sizeThatFits(.unspecified)
            if wraps(x: x, adding: size.width, within: width) {
                y += rowHeight + spacing
                x = 0
                rowHeight = 0
            }
            x += size.width + spacing
            widest = max(widest, x - spacing)
            rowHeight = max(rowHeight, size.height)
        }
        return CGSize(width: min(widest, width), height: y + rowHeight)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let width = proposal.width ?? bounds.width
        // Rows first, so each can be centred once its width is known.
        var rows: [[(index: Int, size: CGSize)]] = [[]]
        var x: CGFloat = 0
        for (index, view) in subviews.enumerated() {
            let size = view.sizeThatFits(.unspecified)
            if wraps(x: x, adding: size.width, within: width) {
                rows.append([])
                x = 0
            }
            rows[rows.count - 1].append((index, size))
            x += size.width + spacing
        }
        var y = bounds.minY
        for row in rows where !row.isEmpty {
            let rowWidth = row.map(\.size.width).reduce(0, +) + spacing * CGFloat(row.count - 1)
            var x = bounds.minX + (centered ? max(0, (bounds.width - rowWidth) / 2) : 0)
            let rowHeight = row.map(\.size.height).max() ?? 0
            for item in row {
                subviews[item.index].place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(item.size))
                x += item.size.width + spacing
            }
            y += rowHeight + spacing
        }
    }

    private func wraps(x: CGFloat, adding itemWidth: CGFloat, within width: CGFloat) -> Bool {
        x > 0 && x + itemWidth > width
    }
}

/// A small selectable label used for metric and filter choices.
struct Chip: View {
    let title: String
    let selected: Bool
    var dimmed = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(Typeface.callout)
                .foregroundStyle(selected ? Color.onCream : (dimmed ? Color.inkMuted : Color.ink))
                .padding(.horizontal, Spacing.m)
                .frame(minHeight: 40)
                .background(selected ? Color.cream : Color.clear, in: .rect(cornerRadius: Metrics.radius))
                .overlay(
                    RoundedRectangle(cornerRadius: Metrics.radius)
                        .stroke(selected ? Color.cream : (dimmed ? Color.inkFaint : Color.chipBorder),
                                style: StrokeStyle(lineWidth: 1, dash: dimmed ? [3, 3] : []))
                )
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}
