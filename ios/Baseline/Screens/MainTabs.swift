import SwiftUI

enum MainTab: String, CaseIterable, Identifiable {
    case today, plan, progress, profile

    var id: String { rawValue }
    var title: String { rawValue.capitalized }
    var symbol: String {
        switch self {
        case .today: "sun.max.fill"
        case .plan: "calendar"
        case .progress: "chart.bar.fill"
        case .profile: "person.crop.circle.fill"
        }
    }
}

/// The four main tabs. The system tab bar is hidden and replaced by
/// `BaselineTabBar`, because iOS 26's glass bar tints itself from the content
/// behind it and can't be set to the reference's dark capsule.
struct MainTabView: View {
    @State private var selection = MainTab.today
    @State private var coach = CoachPresenter()
    @Environment(Session.self) private var session
    @Namespace private var coachZoom

    var body: some View {
        @Bindable var coach = coach
        TabView(selection: $selection) {
            NavigationStack { TodayScreen() }.tabRoot(.today)
            NavigationStack { PlanScreen() }.tabRoot(.plan)
            NavigationStack { ProgressScreen() }.tabRoot(.progress)
            NavigationStack { ProfileScreen() }.tabRoot(.profile)
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            HStack(spacing: Spacing.s) {
                BaselineTabBar(selection: $selection)
                CoachOrbButton().zoomSource(id: "coach", in: coachZoom)
            }
            .padding(.horizontal, 12)
            .padding(.bottom, ThisDevice.tabBarPadding)
        }
        .ignoresSafeArea(.keyboard, edges: .bottom)  // the bar stays put instead of riding up on the keyboard
        .environment(coach)
        .fullScreenCover(isPresented: $coach.isPresented) {
            CoachScreen(opening: coach.opening) { coach.isPresented = false }
                .environment(session)  // passed on by hand: on a Mac this screen opens without it
                .zoomDestination(id: "coach", in: coachZoom)
        }
    }
}

private extension View {
    func tabRoot(_ tab: MainTab) -> some View {
        tag(tab).toolbar(.hidden, for: .tabBar)
    }
}

/// A floating dark capsule with a soft pill behind the selected tab, measured from the design reference.
struct BaselineTabBar: View {
    @Binding var selection: MainTab
    @Namespace private var pill

    var body: some View {
        HStack(spacing: 0) {
            ForEach(MainTab.allCases) { tab in
                let selected = tab == selection
                Button {
                    withAnimation(.snappy(duration: 0.25)) { selection = tab }
                } label: {
                    VStack(spacing: 3) {
                        Image(systemName: tab.symbol)
                            .font(.system(size: 22, weight: .medium))
                            .frame(height: 26)
                        Text(tab.title)
                            .font(Typeface.tab)
                    }
                    .foregroundStyle(Color(hex: 0xFEFCF7))
                    .frame(maxWidth: .infinity, minHeight: 56)
                    .background {
                        if selected {
                            Capsule().fill(Color.white.opacity(0.16)).matchedGeometryEffect(id: "pill", in: pill)
                        }
                    }
                    .contentShape(.capsule)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(tab.title)
                .accessibilityAddTraits(selected ? [.isSelected] : [])
            }
        }
        .padding(5)
        .background {
            // Blurred glass under a dark teal tint, so content scrolling behind stays unreadable.
            Capsule().fill(.ultraThinMaterial)
            Capsule().fill(Color(hex: 0x1E4F63).opacity(0.88))
        }
        .overlay(Capsule().stroke(Color.white.opacity(0.14), lineWidth: 1))
        .shadow(color: .black.opacity(0.25), radius: 12, y: 4)
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Tabs")
    }
}

/// Scrolling page with the standard margins and background.
///
/// Root tabs pass a title (and optionally an accessory such as the sport tabs).
/// The title stays pinned at the top while content scrolls underneath it,
/// progressively blurring as it approaches the top edge. The eyebrow line
/// ("Welcome, …") collapses as you scroll, leaving a compact header.
struct Page<Content: View, Accessory: View, Trailing: View>: View {
    var title: String?
    var eyebrow: String?
    @ViewBuilder let content: () -> Content
    @ViewBuilder let accessory: () -> Accessory
    /// A control at the title's trailing edge, such as the + on Progress.
    @ViewBuilder let trailing: () -> Trailing

    @State private var scrolled: CGFloat = 0
    /// Whether the eyebrow ("Welcome, …") is hidden. It flips in one step, with a
    /// gap between the collapse and expand points: collapsing shortens the header,
    /// which moves the measured scroll position, and a continuous collapse fed back
    /// into itself forever (an infinite layout loop that froze the app).
    @State private var collapsed = false
    @State private var headerFrame: CGRect?
    @ScaledMetric(relativeTo: .callout) private var eyebrowHeight: CGFloat = 22

    init(title: String? = nil, eyebrow: String? = nil,
         @ViewBuilder content: @escaping () -> Content,
         @ViewBuilder accessory: @escaping () -> Accessory,
         @ViewBuilder trailing: @escaping () -> Trailing) {
        self.title = title
        self.eyebrow = eyebrow
        self.content = content
        self.accessory = accessory
        self.trailing = trailing
    }

    var body: some View {
        if let title {
            ScrollView {
                BlurStack(spacing: Spacing.xl, content: content)
                    .padding(.horizontal, Spacing.page)
                    .padding(.top, Spacing.l)
                    .padding(.bottom, Spacing.l)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .environment(\.scrollBlurZone, headerFrame.map(ScrollBlurZone.init(header:)))
            .pinnedHeader {
                header(title)
                    .onGeometryChange(for: CGRect.self, of: { $0.frame(in: .global) }) { headerFrame = $0 }
            }
            .trackScrollOffset($scrolled)
            .onChange(of: scrolled) { _, offset in
                if !collapsed && offset > eyebrowHeight + 16 {
                    withAnimation(.snappy(duration: 0.22)) { collapsed = true }
                } else if collapsed && offset < 4 {
                    withAnimation(.snappy(duration: 0.22)) { collapsed = false }
                }
            }
            .pageBackground()
            .toolbar(.hidden, for: .navigationBar)
        } else {
            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.xl, content: content)
                    .padding(.horizontal, Spacing.page)
                    .padding(.top, Spacing.m)
                    .padding(.bottom, Spacing.l)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .softTopEdge()
            .pageBackground()
        }
    }

    private func header(_ title: String) -> some View {
        let expanded: CGFloat = collapsed ? 0 : 1
        return VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .bottom, spacing: Spacing.m) {
                VStack(alignment: .leading, spacing: 0) {
                    if let eyebrow {
                        Text(eyebrow)
                            .font(Typeface.callout)
                            .lineLimit(1)
                            .frame(height: eyebrowHeight * expanded, alignment: .bottom)
                            .opacity(expanded)
                            .clipped()
                            .padding(.bottom, Spacing.xs * expanded)
                            .accessibilityHidden(expanded == 0)
                    }
                    Text(title).font(Typeface.title).accessibilityAddTraits(.isHeader)
                }
                Spacer(minLength: 0)
                trailing()
            }
            accessory()
                .padding(.top, Accessory.self == EmptyView.self ? 0 : Spacing.l)
        }
        .padding(.horizontal, Spacing.page)
        .padding(.top, Spacing.m)
        .padding(.bottom, Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

extension Page where Trailing == EmptyView {
    init(title: String? = nil, eyebrow: String? = nil,
         @ViewBuilder content: @escaping () -> Content,
         @ViewBuilder accessory: @escaping () -> Accessory) {
        self.init(title: title, eyebrow: eyebrow, content: content, accessory: accessory, trailing: { EmptyView() })
    }
}

extension Page where Accessory == EmptyView {
    init(title: String? = nil, eyebrow: String? = nil,
         @ViewBuilder content: @escaping () -> Content,
         @ViewBuilder trailing: @escaping () -> Trailing) {
        self.init(title: title, eyebrow: eyebrow, content: content, accessory: { EmptyView() }, trailing: trailing)
    }
}

extension Page where Accessory == EmptyView, Trailing == EmptyView {
    init(title: String? = nil, eyebrow: String? = nil, @ViewBuilder content: @escaping () -> Content) {
        self.init(title: title, eyebrow: eyebrow, content: content, accessory: { EmptyView() }, trailing: { EmptyView() })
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
            .sheet(isPresented: $showing) { AddTrainingSheet { showing = false } }
    }
}

enum TrainingRoute: Hashable {
    case blocks
    case history
    case analyze
}

/// Recent training at a glance, then progress by sport, each sport with its own
/// visual analysis. History and ride analysis are one tap from here.
struct ProgressScreen: View {
    @Environment(Session.self) private var session
    @State private var selected: SportView?
    var body: some View {
        let profile = session.account?.profile
        let views = profile?.views ?? []
        let current = selected.flatMap { views.contains($0) ? $0 : nil } ?? views.first ?? .running

        Page(title: "Your progress") {
            GoalProgressSection { selected = $0 }
                .scrollBlur(.uniform)

            BlurStack(spacing: Spacing.m) {
                TrainingConstellation().scrollBlur(.handledInside)
                HStack(spacing: Spacing.s) {
                    NavigationLink(value: TrainingRoute.history) { ProgressLink(title: "History", symbol: "list.bullet") }
                    NavigationLink(value: TrainingRoute.analyze) { ProgressLink(title: "Analyze", symbol: "waveform.path.ecg") }
                }
                .buttonStyle(.plain)
            }
            .scrollBlur(.handledInside)

            if views.count > 1 {
                SportTabs(views: views, current: current) { selected = $0 }
                    .scrollBlur(.uniform)
            }
            SportProgress(sport: current).id(current)
        } trailing: {
            AddTrainingPlusButton()
        }
        .trainingDestinations()
        .navigationDestination(for: TrainingRoute.self) { route in
            switch route {
            case .blocks: BlockCompareView()
            case .history: ActivitiesScreen()
            case .analyze: AnalyzeScreen()
            }
        }
        .navigationDestination(for: AnalysisRoute.self) { RideAnalysisScreen(activity: $0.activity) }
    }
}

/// A small outlined link under the training calendar.
private struct ProgressLink: View {
    let title: String
    let symbol: String

    var body: some View {
        HStack(spacing: Spacing.xs) {
            Image(systemName: symbol).font(.system(size: 11, weight: .semibold)).accessibilityHidden(true)
            Text(title)
        }
        .font(Typeface.caption.weight(.medium))
        .foregroundStyle(.ink)
        .padding(.horizontal, Spacing.m)
        .frame(height: 30)
        .overlay(Capsule().stroke(Color.chipBorder, lineWidth: 1))
        .contentShape(.capsule)
    }
}

/// One sport's progress: its signature analysis first, then weekly volume.
private struct SportProgress: View {
    let sport: SportView

    var body: some View {
        BlurStack(spacing: Spacing.xxl) {
            OverviewCard(sport: sport.rawValue)
            switch sport {
            case .cycling:
                CyclingPowerSection().scrollBlur(.handledInside)
                PowerCurveSection().scrollBlur(.handledInside)
                weekly
            case .running:
                RunningExplorerSection().scrollBlur(.handledInside)
                weekly
            case .triathlon:
                TriathlonBalanceSection().scrollBlur(.handledInside)
                weekly
            case .swimming:
                weekly
            case .strength:
                StrengthProgressPanel()
            }
        }
        .scrollBlur(.handledInside)
    }

    private var weekly: some View {
        BlurStack(spacing: Spacing.l) {
            Text("Weekly volume").font(Typeface.title2).accessibilityAddTraits(.isHeader)
            ProgressPanel(sport: sport)
        }
        .scrollBlur(.handledInside)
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
                        .foregroundStyle(.ink)
                        .padding(.horizontal, Spacing.m)
                        .frame(minHeight: 48)
                        .overlay(alignment: .bottom) {
                            Rectangle().fill(isCurrent ? Color.ink : Color.clear).frame(height: 2.5)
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

/// Opened from Progress: ride analysis, comparisons between training blocks, and (later) the weekly review.
struct AnalyzeScreen: View {
    @State private var section = "rides"

    private let steps = [
        ("Choose a benchmark", "A session you repeat on purpose, such as 3 × 8 minutes on the trainer, a swim set of 8 × 100, or a running route."),
        ("Pick two training blocks", "Two date ranges, plus context such as indoor or outdoor, pool length, or equipment."),
        ("See the evidence", "The matching sessions side by side, how many there are in each block, and why any other sessions were left out."),
    ]

    var body: some View {
        Page {
            ChoiceGroup(label: "Section", selection: $section, options: [("rides", "Rides"), ("compare", "Compare"), ("review", "Review")])
            if section == "rides" {
                RidesAnalysisSection()
            } else if section == "compare" {
                NavigationLink(value: TrainingRoute.blocks) { BluePill(title: "Compare training blocks") }
                    .buttonStyle(.plain)
                    .accessibilityHint("This month against the last, or any two periods")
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
        .navigationTitle("Analyze")
        .navigationBarTitleDisplayMode(.inline)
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

/// Analyze → Rides: training zones and the rides with recorded samples.
private struct RidesAnalysisSection: View {
    @Environment(Session.self) private var session
    @State private var rides: [Activity]?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            TrainingZonesCard()
            NavigationLink(value: PlanRoute.nextWorkout) { BluePill(title: "Suggested next ride") }
                .buttonStyle(.plain)

            VStack(alignment: .leading, spacing: 0) {
                Eyebrow("Rides with power or heart rate").padding(.bottom, Spacing.s)
                Rule()
                if let rides {
                    if rides.isEmpty {
                        Text("Import a .fit file from a ride with a power meter or heart-rate strap to see its analysis here.")
                            .font(Typeface.callout).foregroundStyle(.inkMuted).padding(.vertical, Spacing.m)
                    }
                    ForEach(rides) { ride in
                        NavigationLink(value: AnalysisRoute(activity: ride)) { ActivityRow(activity: ride) }
                            .buttonStyle(.plain)
                            .overlay(alignment: .bottom) { Rule() }
                    }
                } else {
                    ProgressView().frame(maxWidth: .infinity, minHeight: 80)
                }
            }
        }
        .scrollBlur(.handledInside)
        .task(id: session.dataVersion) {
            rides = (try? await session.analysableRides())?.results ?? []
        }
    }
}

struct AnalysisRoute: Hashable {
    let activity: Activity

    static func == (a: AnalysisRoute, b: AnalysisRoute) -> Bool { a.activity.id == b.activity.id }
    func hash(into hasher: inout Hasher) { hasher.combine(activity.id) }
}
