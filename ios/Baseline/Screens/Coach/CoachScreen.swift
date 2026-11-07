import SwiftUI

/// Opens the coach from anywhere. There's one coach, and it's never more than a tap away.
@MainActor @Observable
final class CoachPresenter {
    var isPresented = false
    var startsListening = false

    func open(listening: Bool = false) {
        startsListening = listening
        isPresented = true
    }
}

/// Talk to Baseline: say what's different, watch the week change, approve it.
struct CoachScreen: View {
    @Environment(Session.self) private var session
    let startsListening: Bool
    let close: () -> Void

    private struct Exchange {
        var asked: String
        var reply: CoachReply?
    }

    @State private var text = ""
    @State private var status: CoachStatus?
    @State private var exchange: Exchange?
    @State private var thinking = false
    @State private var problem: String?
    @State private var voice = VoiceCapture()
    @State private var speaker = CoachSpeaker()
    @State private var buildingPlan = false
    @AppStorage("coach.speaksReplies") private var speaksReplies = false
    @FocusState private var typing: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let background = Color(hex: 0x1B2730)
    private static let sphereSize: CGFloat = 268

    private var mood: CoachSphere.Mood {
        if voice.isListening { return .listening }
        if thinking || voice.phase == .finishing { return .thinking }
        return .idle
    }

    /// The sphere steps back once there's something to read.
    private var sphereScale: CGFloat { exchange == nil ? 1 : 0.3 }

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(spacing: Spacing.l) {
                    CoachSphere(mood: mood, level: voice.level, size: Self.sphereSize)
                        .scaleEffect(sphereScale)
                        .frame(width: Self.sphereSize * sphereScale, height: Self.sphereSize * sphereScale)
                        .padding(.top, exchange == nil ? Spacing.xxl : 0)
                    if let exchange {
                        conversation(exchange)
                    } else {
                        welcome
                    }
                }
                .padding(.horizontal, Spacing.l)
                .padding(.bottom, Spacing.l)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.interactively)
            inputBar
        }
        .background(Self.background.ignoresSafeArea())
        .foregroundStyle(.ink)
        .font(Typeface.body)
        .tint(.ink)
        .task { await loadStatus() }
        .task {
            if startsListening { await toggleVoice() }
        }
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
    }

    private var header: some View {
        HStack {
            Text("BASELINE / COACH").font(Typeface.caption).tracking(1.4).foregroundStyle(.inkMuted)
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
        .padding(.leading, Spacing.l)
        .padding(.trailing, Spacing.s)
        .padding(.top, Spacing.xs)
    }

    private var welcome: some View {
        VStack(spacing: Spacing.m) {
            Text(voice.isListening ? "Listening…" : "What can I help with?").font(Typeface.title2).accessibilityAddTraits(.isHeader)
            Text("Your training, your schedule, your goals.").font(Typeface.callout).foregroundStyle(.inkMuted)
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

    @ViewBuilder
    private func conversation(_ exchange: Exchange) -> some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            if !exchange.asked.isEmpty {
                Text("“\(exchange.asked)”").font(Typeface.callout).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let reply = exchange.reply {
                if let proposal = reply.proposal {
                    ProposalView(proposal: proposal)
                } else {
                    Text(reply.reply).font(Typeface.lead).fixedSize(horizontal: false, vertical: true)
                    if reply.action == "build_plan" || reply.action == "change_goals" {
                        Button(reply.action == "build_plan" ? "Build your plan" : "Change goals") { buildingPlan = true }
                            .buttonStyle(.primary)
                    }
                    if !reply.suggestions.isEmpty { suggestions(reply.suggestions) }
                }
                if reply.modelAvailable == false {
                    Text("The local model isn't reachable, so this used Baseline's rules.")
                        .font(Typeface.caption).foregroundStyle(.inkMuted)
                }
            } else {
                Text("Working it out…").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            FormAlert(message: problem)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var inputBar: some View {
        VStack(spacing: Spacing.xs) {
            if let message = voice.problem, exchange == nil {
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
        .padding(.horizontal, Spacing.l)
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
        withAnimation(reduceMotion ? nil : .spring(duration: 0.55, bounce: 0.18)) {
            exchange = Exchange(asked: trimmed, reply: nil)
            thinking = true
        }
        Task {
            do {
                let reply = try await session.sendToCoach(trimmed)
                withAnimation(reduceMotion ? nil : .smooth(duration: 0.4)) {
                    exchange?.reply = reply
                    thinking = false
                }
                if speaksReplies { speaker.say(reply.proposal?.explanation ?? reply.reply) }
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
                exchange?.reply = CoachReply(reply: "That didn't reach Baseline. Nothing changed.", proposal: nil, suggestions: [],
                                             action: nil, source: "app", modelAvailable: nil, safety: false)
                thinking = false
            }
        }
    }
}

/// The small sphere beside the tab bar: the coach, on every screen.
struct CoachOrbButton: View {
    @Environment(CoachPresenter.self) private var coach

    var body: some View {
        Button { coach.open() } label: {
            CoachSphere(size: 44, compact: true)
                .frame(width: 66, height: 66)
                .background {
                    Circle().fill(.ultraThinMaterial)
                    Circle().fill(Color(hex: 0x16303F).opacity(0.92))
                }
                .overlay(Circle().stroke(Color.white.opacity(0.14), lineWidth: 1))
                .shadow(color: .black.opacity(0.25), radius: 12, y: 4)
                .contentShape(.circle)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Coach")
        .accessibilityHint("Say or type what's different this week")
    }
}

/// On Today: the coach, with a question that fits the day.
struct CoachPrompt: View {
    @Environment(CoachPresenter.self) private var coach
    let prompt: String
    /// One short observation from recorded training, when there is one.
    var observation: String?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s + 2) {
            HStack(spacing: Spacing.s) {
                CoachSphere(size: 22, compact: true)
                Text("Your coach").font(Typeface.headline)
            }
            if let observation {
                Text(observation).font(Typeface.callout).fixedSize(horizontal: false, vertical: true)
            }
            Text(prompt).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: Spacing.s) {
                Button { coach.open() } label: {
                    Text("Ask Baseline…").foregroundStyle(.inkMuted).frame(maxWidth: .infinity, alignment: .leading).contentShape(.rect)
                }
                .buttonStyle(.plain)
                .frame(minHeight: 44)
                Button { coach.open(listening: true) } label: {
                    Image(systemName: "mic").font(.system(size: 18)).foregroundStyle(.ice).frame(width: 40, height: 40).contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Speak to your coach")
            }
            .padding(.leading, Spacing.l)
            .padding(.trailing, Spacing.xs)
            .overlay(RoundedRectangle(cornerRadius: 25).stroke(Color.white.opacity(0.28), lineWidth: 1))
        }
        .padding(Spacing.l)
        .background(Color.white.opacity(0.07), in: .rect(cornerRadius: 18))
    }
}
