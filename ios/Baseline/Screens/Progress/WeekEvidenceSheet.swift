import SwiftUI

/// Every activity in one week, whether it counted toward the number, and why not.
struct WeekEvidenceSheet: View {
    @Environment(Session.self) private var session
    @Environment(\.dismiss) private var dismiss
    let query: ProgressQuery
    let start: String

    @State private var detail: WeekDetail?
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            Page {
                if let detail {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Text(detail.metric.label + (detail.inProgress ? " · week in progress" : ""))
                            .font(Typeface.callout).foregroundStyle(.inkMuted)
                        Text(detail.display).font(Typeface.title).monospacedDigit()
                    }
                    ForEach(detail.segments, id: \.key) { segment in
                        HStack {
                            Text(segment.label).foregroundStyle(.inkMuted)
                            Spacer()
                            Text(segment.display).monospacedDigit()
                        }
                    }
                    VStack(alignment: .leading, spacing: 0) {
                        Eyebrow("Activities this week").padding(.bottom, Spacing.s)
                        Rule()
                        ForEach(detail.activities) { item in
                            NavigationLink(value: item.id) { EvidenceRow(item: item) }
                                .buttonStyle(.plain)
                                .overlay(alignment: .bottom) { Rule() }
                        }
                    }
                    Text(detail.metric.definition).font(Typeface.callout).foregroundStyle(.inkMuted)
                        .fixedSize(horizontal: false, vertical: true)
                } else if let problem {
                    FormAlert(message: problem)
                } else {
                    ProgressView().frame(maxWidth: .infinity, minHeight: 160)
                }
            }
            .navigationTitle(detail?.period ?? "Week")
            .navigationBarTitleDisplayMode(.inline)
            .navigationDestination(for: Int.self) { ActivityDetailView(activityID: $0) }
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
            .task(id: session.dataVersion) {
                do {
                    detail = try await session.week(query, start: start)
                } catch {
                    problem = (error as? APIError ?? .unreachable).errorDescription
                }
            }
        }
    }
}

private struct EvidenceRow: View {
    let item: WeekActivity

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            if let sport = SportView(rawValue: item.sport) {
                SportIcon(sport: sport, size: 28)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(item.name)
                Text(item.localDate).font(Typeface.caption).foregroundStyle(.inkMuted)
                if let reason = item.reason {
                    Text("Not counted: \(reason)").font(Typeface.callout).foregroundStyle(.danger)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(item.included ? "Counted" : "Not counted").font(Typeface.caption).foregroundStyle(.inkMuted)
                if let contribution = item.contribution {
                    Text(contribution).monospacedDigit()
                }
            }
        }
        .padding(.vertical, Spacing.m)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}
