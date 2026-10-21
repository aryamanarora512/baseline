import SwiftUI

struct MainTabView: View {
    var body: some View {
        TabView {
            NavigationStack { ProgressScreen() }
                .tabItem { Label("Progress", systemImage: "chart.bar") }
            NavigationStack { ActivitiesScreen() }
                .tabItem { Label("Activities", systemImage: "list.bullet") }
            NavigationStack { AnalyzeScreen() }
                .tabItem { Label("Analyze", systemImage: "square.split.2x1") }
            NavigationStack { ProfileScreen() }
                .tabItem { Label("Profile", systemImage: "person.crop.circle") }
        }
    }
}

/// Scrolling page with the standard margins and background. Root tabs pass a
/// title, drawn large in the page itself instead of in a navigation bar.
struct Page<Content: View>: View {
    var title: String?
    var eyebrow: String?
    @ViewBuilder let content: () -> Content

    var body: some View {
        if let title {
            scroll {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    if let eyebrow { Text(eyebrow).font(Typeface.callout).foregroundStyle(.inkMuted) }
                    Text(title).font(Typeface.title).accessibilityAddTraits(.isHeader)
                }
                content()
            }
            .toolbar(.hidden, for: .navigationBar)
            .statusBarBackdrop()
        } else {
            scroll(content)
        }
    }

    private func scroll(@ViewBuilder _ inner: () -> some View) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.xl, content: inner)
                .padding(.horizontal, Spacing.l)
                .padding(.vertical, Spacing.l)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .pageBackground()
    }
}

/// Opens "Add training" as a sheet from any tab.
struct AddTrainingButton: View {
    enum Style { case primary, secondary }
    var style: Style = .primary
    @State private var showing = false

    var body: some View {
        Group {
            if style == .primary {
                Button("Add training") { showing = true }.buttonStyle(.primary)
            } else {
                Button("Add training") { showing = true }.buttonStyle(.secondary)
            }
        }
            .sheet(isPresented: $showing) {
                NavigationStack {
                    Page {
                        Text("Import an exported file or log a session yourself.").foregroundStyle(.inkMuted)
                        DataSourcesView()
                    }
                    .navigationTitle("Add training")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) { Button("Done") { showing = false } }
                    }
                }
            }
    }
}

struct ProgressScreen: View {
    @Environment(Session.self) private var session
    @State private var selected: SportView?

    var body: some View {
        let profile = session.account?.profile
        let views = profile?.views ?? []
        let current = selected.flatMap { views.contains($0) ? $0 : nil } ?? views.first ?? .running

        Page(title: "Progress", eyebrow: profile.map { "Welcome, \($0.displayName)" }) {
            if views.count > 1 {
                SportTabs(views: views, current: current) { selected = $0 }
            }
            if current == .strength {
                EmptyStateCard(
                    sport: .strength,
                    title: "Strength logging isn't available yet",
                    message: "Sets, reps, and weight by exercise are coming in the next update. Rides, runs, and swims can be added now."
                ) { AddTrainingButton() }
            } else {
                ProgressPanel(sport: current).id(current)
            }
        }
    }
}

/// Horizontal sport tabs. When they overflow, the trailing edge fades so it's
/// clear there is more to scroll to.
private struct SportTabs: View {
    let views: [SportView]
    let current: SportView
    let select: (SportView) -> Void

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: Spacing.xs) {
                ForEach(views) { view in
                    let isCurrent = view == current
                    Button { select(view) } label: {
                        HStack(spacing: Spacing.s) {
                            SportIcon(sport: view, size: 22)
                            Text(view.label)
                        }
                        .foregroundStyle(isCurrent ? Color.ink : Color.inkMuted)
                        .padding(.horizontal, Spacing.m)
                        .frame(minHeight: 44)
                        .overlay(alignment: .bottom) {
                            Rectangle().fill(isCurrent ? Color.ink : Color.clear).frame(height: 2)
                        }
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(isCurrent ? .isSelected : [])
                }
            }
            .padding(.trailing, Spacing.xxl)
        }
        .mask(
            HStack(spacing: 0) {
                Rectangle()
                LinearGradient(colors: [.black, .black.opacity(0)], startPoint: .leading, endPoint: .trailing).frame(width: 36)
            }
        )
        .overlay(alignment: .bottom) { Rule() }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Sport")
    }
}

/// Analysis lives here: comparisons between training blocks, and (later) the weekly review.
struct AnalyzeScreen: View {
    @State private var section = "compare"

    private let steps = [
        ("Choose a benchmark", "A session you repeat on purpose, such as 3 × 8 minutes on the trainer, a swim set of 8 × 100, or a running route."),
        ("Pick two training blocks", "Two date ranges, plus context such as indoor or outdoor, pool length, or equipment."),
        ("See the evidence", "The matching sessions side by side, how many there are in each block, and why any other sessions were left out."),
    ]

    var body: some View {
        Page(title: "Analyze") {
            ChoiceGroup(label: "Section", selection: $section, options: [("compare", "Compare"), ("review", "Weekly review")])
            if section == "compare" {
                Text("See what changed between two training blocks in a session you repeat.").foregroundStyle(.inkMuted)
                numbered(steps)
                EmptyStateCard(
                    title: "Saved benchmarks aren't available yet",
                    message: "Comparisons need sessions marked as the same benchmark in each of two blocks. This is the next part of Baseline being built."
                ) { EmptyView() }
            } else {
                Text("A short weekly look at what changed, with the sessions behind each observation.").foregroundStyle(.inkMuted)
                numbered([
                    ("Add a little context", "After a session: what it was meant to do, how hard it felt, and whether it went as planned."),
                    ("Read up to three observations", "Each one links to the sessions it's based on and says what's missing."),
                    ("Choose your next step", "At most one suggestion, which you can accept, edit, or dismiss. Nothing changes your plan automatically."),
                ])
                EmptyStateCard(
                    title: "Weekly review isn't available yet",
                    message: "It needs check-ins, which come after benchmarks. Progress already shows your weekly totals."
                ) { EmptyView() }
            }
        }
    }

    private func numbered(_ items: [(String, String)]) -> some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            ForEach(Array(items.enumerated()), id: \.offset) { index, item in
                HStack(alignment: .firstTextBaseline, spacing: Spacing.m) {
                    Text("\(index + 1)").font(Typeface.title2).frame(width: 24, alignment: .leading)
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Text(item.0).font(Typeface.headline)
                        Text(item.1).font(Typeface.callout).foregroundStyle(.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .accessibilityElement(children: .combine)
            }
        }
    }
}
