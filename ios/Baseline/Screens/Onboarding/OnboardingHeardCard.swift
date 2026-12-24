import SwiftUI

/// What the coach heard in onboarding, each part with the athlete's own words under it.
/// A part that sets an answer (goals, days, session length) opens that question to change it.
struct OnboardingHeardCard: View {
    let result: OnboardingResult
    let edit: (String?) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            if let safety = result.safety {
                SafetyNote(safety: safety)
            }
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(result.heard.enumerated()), id: \.element.id) { index, item in
                    if index > 0 { Rule() }
                    if item.field != nil {
                        Button { edit(item.field) } label: {
                            HeardRow(item: item, editable: true)
                        }
                        .buttonStyle(.plain)
                        .accessibilityHint("Changes this")
                    } else {
                        HeardRow(item: item, editable: false)
                    }
                }
            }
            .card(padding: Spacing.l)
            ForEach(result.notes, id: \.self) { note in
                Text(note).font(Typeface.caption).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

private struct HeardRow: View {
    let item: OnboardingResult.Heard
    let editable: Bool

    var body: some View {
        HStack(alignment: .center, spacing: Spacing.m) {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(item.text).font(Typeface.body).fixedSize(horizontal: false, vertical: true)
                if let quote = item.quote {
                    Text("“\(quote)”").font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 0)
            if editable {
                Image(systemName: "chevron.right").font(.system(size: 13, weight: .medium)).foregroundStyle(.inkFaint)
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, Spacing.m)
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// Said before anything else when they mentioned pain, an injury, or a condition. Never saved.
private struct SafetyNote: View {
    let safety: OnboardingResult.Safety

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            Image(systemName: safety.urgent ? "exclamationmark.triangle" : "cross.case")
                .font(.system(size: 16))
                .foregroundStyle(safety.urgent ? Color.danger : Color.info)
                .padding(.top, 2)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(safety.text).font(Typeface.body).foregroundStyle(safety.urgent ? Color.danger : Color.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text("“\(safety.quote)”").font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
        }
        .card(padding: Spacing.l)
        .accessibilityElement(children: .combine)
    }
}
