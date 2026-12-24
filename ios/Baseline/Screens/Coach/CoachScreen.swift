import SwiftUI

/// Opens the coach from anywhere. There's one coach, and it's never more than a tap away.
@MainActor @Observable
final class CoachPresenter {
    var isPresented = false
    /// What the athlete tapped to get here, so the coach can start from it.
    var opening: TodayState.Insight?

    func open(from insight: TodayState.Insight? = nil) {
        opening = insight
        isPresented = true
    }
}

/// Talk to Baseline: say what's different, watch the week change, approve it.
///
/// The conversation lasts while the screen is open. Each message carries the turns before it,
/// so the coach can follow on from what was said; closing the screen ends it, and nothing of it
/// is kept on the phone or the server.
struct CoachScreen: View {
    @Environment(Session.self) private var session
    var opening: TodayState.Insight?
    let close: () -> Void

    private struct Exchange: Identifiable {
        let id = UUID()
        var asked: String
        var reply: CoachReply?
    }

    @State private var text = ""
    @State private var status: CoachStatus?
    @State private var exchanges: [Exchange] = []
    @State private var thinking = false
    @State private var problem: String?
    @State private var voice = VoiceCapture()
    @State private var speaker = CoachSpeaker()
    @State private var buildingPlan = false
    @State private var reviewing: CoachPlanDraft?
    @AppStorage("coach.speaksReplies") private var speaksReplies = false
    @FocusState private var typing: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let background = Color(hex: 0x1B2730)
    private static let lampSize: CGFloat = 176

    private var mood: CoachLamp.Mood {
        if voice.isListening { return .listening }
        if thinking || voice.phase == .finishing { return .thinking }
        return .idle
    }

    private var started: Bool { !exchanges.isEmpty || opening != nil }

    /// The lamp steps back once there's something to read.
    private var lampScale: CGFloat { started ? 0.3 : 1 }

    /// What's been said so far, for the coach to read with the next message. A reply that never
    /// reached Baseline isn't part of it.
    private var history: [ConversationTurn] {
        exchanges.flatMap { exchange -> [ConversationTurn] in
            guard let reply = exchange.reply, reply.source != "app" else { return [] }
            return [ConversationTurn(role: .athlete, text: exchange.asked), ConversationTurn(role: .coach, text: reply.reply)]
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(spacing: Spacing.l) {
                        CoachLamp(mood: mood, level: voice.level, size: Self.lampSize)
                            .scaleEffect(lampScale)
                            .frame(width: Self.lampSize * lampScale, height: Self.lampSize * lampScale)
                            .padding(.top, started ? Spacing.m : Spacing.xxxl + Spacing.m)
                            .padding(.bottom, started ? 0 : Spacing.l)
                        if !exchanges.isEmpty {
                            VStack(alignment: .leading, spacing: Spacing.xxl) {
                                ForEach(exchanges) { exchange in
                                    conversation(exchange, latest: exchange.id == exchanges.last?.id)
                                        .id(exchange.id)
                                }
                            }
                        } else if let opening {
                            openedFrom(opening)
                        } else {
                            welcome
                        }
                    }
                    .padding(.horizontal, Spacing.page)
                    .padding(.bottom, Spacing.l)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.interactively)
                // The newest exchange is read from its top: the question, then the reply under it.
                .onChange(of: exchanges.last?.id) { _, _ in showLatest(proxy) }
                .onChange(of: thinking) { _, _ in showLatest(proxy) }
            }
            inputBar
        }
        .background(Self.background.ignoresSafeArea())
        .foregroundStyle(.ink)
        .font(Typeface.body)
        .tint(.ink)
        .task { await loadStatus() }
        .onChange(of: voice.transcript) { _, new in
            if !new.isEmpty { text = new }
        }
        .onDisappear {
            voice.cancel()
            speaker.stop()
        }
        .fullScreenCover(isPresented: $buildingPlan) {
            PlanSetupFlow {
                buildingPlan = false
                close()
            }
        }
        .fullScreenCover(item: $reviewing) { draft in
            PlanSetupFlow(prefill: draft) {
                reviewing = nil
                close()
            }
        }
    }

    private var header: some View {
        HStack {
            Text("Coach").font(Typeface.headline)
                .accessibilityAddTraits(.isHeader)
            Spacer()
            Button {
                speaksReplies.toggle()
                if !speaksReplies { speaker.stop() }
            } label: {
                Image(systemName: speaksReplies ? "speaker.wave.2.fill" : "speaker.slash")
                    .font(.system(size: 15)).frame(width: 40, height: 40).contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(speaksReplies ? "Spoken replies on" : "Spoken replies off")
            Button(action: close) {
                Image(systemName: "xmark").font(.system(size: 16, weight: .medium)).frame(width: 40, height: 40).contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Close")
        }
        .padding(.leading, Spacing.page)
        .padding(.trailing, Spacing.s)
        .padding(.top, Spacing.xs)
    }

    /// Opened from a line on Today: start from it, not from a blank question.
    private func openedFrom(_ insight: TodayState.Insight) -> some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            Eyebrow(insight.goalLabel)
            Text(insight.text).font(Typeface.lead).fixedSize(horizontal: false, vertical: true)
            suggestions(insight.suggestions)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var welcome: some View {
        VStack(spacing: Spacing.m) {
            Text(voice.isListening ? "Listening…" : "What can I help with?").font(Typeface.title2).accessibilityAddTraits(.isHeader)
            Text("Ask about a session, move a day, or check how you're doing.").font(Typeface.callout).foregroundStyle(.inkMuted)
                .multilineTextAlignment(.center)
            if let status, status.modelAvailable == false {
                Text("The local model isn't reachable, so I'm using Baseline's rules. I can still change your schedule.")
                    .font(Typeface.caption).foregroundStyle(.inkMuted).multilineTextAlignment(.center)
            }
            suggestions(status?.suggestions ?? [])
                .padding(.top, Spacing.s)
        }
        .padding(.top, Spacing.l)
    }

    private func suggestions(_ items: [String]) -> some View {
        FlowLayout {
            ForEach(items, id: \.self) { item in
                Button { send(item) } label: {
                    Text(item).font(Typeface.callout)
                        .padding(.horizontal, Spacing.m)
                        .frame(minHeight: 38)
                        .overlay(Capsule().stroke(Color.white.opacity(0.28), lineWidth: 1))
                        .contentShape(.capsule)
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func showLatest(_ proxy: ScrollViewProxy) {
        guard let id = exchanges.last?.id else { return }
        Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(120))
            withAnimation(reduceMotion ? nil : Motion.standard) { proxy.scrollTo(id, anchor: .top) }
        }
    }

    /// One question and its reply. Only the newest offers next steps; earlier ones stay as they were said.
    @ViewBuilder
    private func conversation(_ exchange: Exchange, latest: Bool) -> some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            if !exchange.asked.isEmpty {
                Text("“\(exchange.asked)”").font(Typeface.callout).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let reply = exchange.reply {
                // A change asked for directly is explained on its board; a reply that suggests one
                // (after soccer, say) has its own words first.
                if reply.proposal == nil || reply.reply != reply.proposal?.explanation {
                    Text(reply.reply).font(Typeface.lead).fixedSize(horizontal: false, vertical: true)
                }
                if let report = reply.report { CoachReportCard(report: report) }
                if let workout = reply.workout { CoachWorkoutCard(session: workout) }
                if let routine = reply.routine { CoachRoutineCard(routine: routine) }
                if let proposal = reply.proposal {
                    ProposalView(proposal: proposal)
                }
                if let draft = reply.draft {
                    DraftCard(draft: draft) { reviewing = draft }
                }
                if let sources = reply.sources, !sources.isEmpty {
                    SourcesNote(sources: sources)
                }
                if latest && (reply.action == "build_plan" || reply.action == "change_goals") {
                    Button(reply.action == "build_plan" ? "Build your plan" : "Change goals") { buildingPlan = true }
                        .buttonStyle(.primary)
                }
                if latest && !reply.suggestions.isEmpty { suggestions(reply.suggestions) }
                if reply.modelAvailable == false {
                    Text("The local model isn't reachable, so this used Baseline's rules.")
                        .font(Typeface.caption).foregroundStyle(.inkMuted)
                }
            } else {
                Text("Working it out…").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            if latest { FormAlert(message: problem) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var inputBar: some View {
        VStack(spacing: Spacing.xs) {
            if let message = voice.problem, exchanges.isEmpty {
                Text(message).font(Typeface.caption).foregroundStyle(.inkMuted).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, Spacing.l)
            }
            HStack(spacing: Spacing.s) {
                TextField("Ask anything…", text: $text, axis: .vertical)
                    .lineLimit(1...3)
                    .focused($typing)
                    .submitLabel(.send)
                    .onSubmit { send(text) }
                    .disabled(voice.isListening)
                if text.isEmpty && !voice.isListening {
                    Button { typing = true } label: {
                        Image(systemName: "keyboard").font(.system(size: 17)).frame(width: 36, height: 36).contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Type")
                }
                if !text.isEmpty && !voice.isListening {
                    Button { send(text) } label: {
                        Image(systemName: "arrow.up").font(.system(size: 16, weight: .semibold)).foregroundStyle(Color.onCream)
                            .frame(width: 36, height: 36).background(Color.cream, in: .circle)
                    }
                    .buttonStyle(.plain)
                    .disabled(thinking)
                    .accessibilityLabel("Send")
                } else {
                    Button { Task { await toggleVoice() } } label: {
                        Image(systemName: voice.isListening ? "stop.fill" : "mic")
                            .font(.system(size: 18))
                            .foregroundStyle(voice.isListening ? Color.chartLine : Color.ice)
                            .frame(width: 36, height: 36)
                            .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(voice.isListening ? "Stop listening" : "Speak")
                }
            }
            .padding(.leading, Spacing.l)
            .padding(.trailing, Spacing.s)
            .frame(minHeight: 54)
            .overlay(RoundedRectangle(cornerRadius: 27).stroke(Color.white.opacity(0.28), lineWidth: 1))
        }
        .padding(.horizontal, Spacing.page)
        .padding(.top, Spacing.s)
        .padding(.bottom, Spacing.s)
        .sensoryFeedback(.impact(weight: .light), trigger: voice.isListening)
    }

    private func toggleVoice() async {
        if voice.isListening {
            voice.stop()
        } else {
            speaker.stop()
            typing = false
            text = ""
            await voice.start()
        }
    }

    private func loadStatus() async {
        status = try? await session.coachStatus()
    }

    private func send(_ words: String) {
        let trimmed = words.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, !thinking else { return }
        typing = false
        text = ""
        problem = nil
        speaker.stop()
        let earlier = history
        let asking = Exchange(asked: trimmed, reply: nil)
        withAnimation(reduceMotion ? nil : Motion.standard) {
            exchanges.append(asking)
            thinking = true
        }
        Task {
            do {
                let reply = try await session.sendToCoach(trimmed, context: opening?.text, history: earlier)
                withAnimation(reduceMotion ? nil : Motion.standard) {
                    answer(asking.id, with: reply)
                    thinking = false
                }
                if speaksReplies { speaker.say(reply.reply) }
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
                answer(asking.id, with: CoachReply(reply: "That didn't reach Baseline. Nothing changed.", proposal: nil, suggestions: [],
                                                   action: nil, source: "app", modelAvailable: nil, safety: false))
                thinking = false
            }
        }
    }

    private func answer(_ id: UUID, with reply: CoachReply) {
        if let index = exchanges.firstIndex(where: { $0.id == id }) { exchanges[index].reply = reply }
    }
}

/// The lamp beside the tab bar: the coach, on every screen. It brightens under your finger.
struct CoachOrbButton: View {
    @Environment(CoachPresenter.self) private var coach

    var body: some View {
        Button { coach.open() } label: { EmptyView() }
            .buttonStyle(LampButtonStyle())
            .accessibilityLabel("Coach")
            .accessibilityHint("Say or type what's different this week")
    }
}

private struct LampButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        CoachLamp(size: 52, isPressed: configuration.isPressed)
            .scaleEffect(configuration.isPressed ? 0.94 : 1)
            .animation(Motion.quick, value: configuration.isPressed)
            .frame(width: 66, height: 66)
            .contentShape(.circle)
            .sensoryFeedback(.impact(weight: .light), trigger: configuration.isPressed) { _, pressed in pressed }
    }
}

/// On Today: one short line about your goals. Tapping it opens the coach, starting from that line.
struct CoachInsightRow: View {
    @Environment(CoachPresenter.self) private var coach
    let insight: TodayState.Insight

    var body: some View {
        Button { coach.open(from: insight) } label: {
            HStack(alignment: .center, spacing: Spacing.m) {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    HStack(spacing: Spacing.s) {
                        CoachLampDot(size: 9)
                        Text("Coach").font(Typeface.label).foregroundStyle(.inkMuted)
                    }
                    Text(insight.text).font(Typeface.callout).fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkFaint).accessibilityHidden(true)
            }
            .padding(.horizontal, Spacing.l)
            .padding(.vertical, Spacing.m)
            .background(.surface, in: .rect(cornerRadius: Metrics.cardRadius))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityHint("Opens your coach, starting from this")
    }
}

/// A plan the coach built from one sentence: why each kind of session is there, what had to
/// give, and the way to look at the whole week before anything changes.
private struct DraftCard: View {
    let draft: CoachPlanDraft
    let review: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            ForEach(draft.reasons) { reason in
                VStack(alignment: .leading, spacing: 2) {
                    Text(reason.title).font(Typeface.headline)
                    Text(reason.reason).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
            }
            if !draft.tradeoffs.isEmpty {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Eyebrow("Worth knowing")
                    ForEach(draft.tradeoffs, id: \.self) { line in
                        Text(line).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            Button("Review this plan", action: review).buttonStyle(.primary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// What an answer drew on, folded away until asked for: papers behind library entries, which
/// open on PubMed, and pages of the coach's own documents.
private struct SourcesNote: View {
    let sources: [CoachSource]
    @State private var isOpen = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var summary: String {
        let papers = sources.filter { !$0.isDocument }.count, pages = sources.count - papers
        if pages == 0 { return papers == 1 ? "From 1 source in Baseline's library" : "From \(papers) sources in Baseline's library" }
        if papers == 0 { return pages == 1 ? "From the coach's documents" : "From \(pages) pages of the coach's documents" }
        return "From Baseline's library and the coach's documents"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Button {
                withAnimation(reduceMotion ? nil : .smooth(duration: 0.22)) { isOpen.toggle() }
            } label: {
                HStack(spacing: 6) {
                    Image(systemName: "book.closed")
                    Text(summary)
                    Image(systemName: isOpen ? "chevron.up" : "chevron.down").imageScale(.small)
                }
                .font(Typeface.caption)
                .foregroundStyle(.inkMuted)
                .frame(minHeight: 32)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(isOpen ? "Hides the sources" : "Shows the sources")
            if isOpen {
                ForEach(sources) { source in
                    if source.isDocument {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(source.title).font(Typeface.caption).multilineTextAlignment(.leading)
                            Text(source.page.map { "Page \($0), from the coach's documents." } ?? "From the coach's documents.")
                                .font(Typeface.caption).foregroundStyle(.inkMuted)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                    } else if let url = URL(string: source.url) {
                        Link(destination: url) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(source.title).font(Typeface.caption).multilineTextAlignment(.leading)
                                Text([source.journal, source.year.map(String.init)].compactMap { $0 }.joined(separator: ", ") + ". \(source.design).")
                                    .font(Typeface.caption).foregroundStyle(.inkMuted).multilineTextAlignment(.leading)
                            }
                            .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                if sources.contains(where: { !$0.reviewed && !$0.isDocument }) {
                    Text("Library entries are written from each paper's abstract. Not yet reviewed by a person.")
                        .font(Typeface.caption).foregroundStyle(.inkMuted)
                }
                if sources.contains(where: \.isDocument) {
                    Text("The coach's documents are added by whoever runs Baseline, and aren't reviewed.")
                        .font(Typeface.caption).foregroundStyle(.inkMuted)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
