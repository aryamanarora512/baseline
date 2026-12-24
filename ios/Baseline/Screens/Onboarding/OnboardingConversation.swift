import SwiftUI

/// The first conversation with the coach, in place of the setup forms.
///
/// The server owns the questions. Each has answers to tap, and anything typed goes to the
/// server's rules, which ask again instead of guessing. Then the open question: the server
/// reads it and sends back what it heard, with the athlete's own words behind each part. The
/// coach may answer and ask a question or two first; the athlete can reply in their own words
/// or go straight to what was heard. Nothing is saved until the athlete taps "See my week".
/// The plan starts from the setup flow's review step, where they can still change any answer.
struct OnboardingConversation: View {
    @Environment(Session.self) private var session
    @Environment(MeasurementStore.self) private var measurements
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let useForms: () -> Void

    enum Stage: Equatable {
        /// `blocked` holds the question whose answer stopped setup, so a typo can be corrected.
        /// `conversation`: the coach answered and asked something. `followUp`: it offered answers to tap.
        case loading, asking(Int), open, reading, conversation, followUp, heard, blocked(Int), failed(String)
    }

    struct Line: Identifiable, Equatable {
        enum Speaker { case coach, athlete }
        let id = UUID()
        var speaker: Speaker
        var text: String
        var detail: String?
        /// The question an answer belongs to, so tapping it goes back to change it.
        var question: Int?
    }

    private struct Opening: Identifiable {
        var question: PlanDraft.Question
        var id: PlanDraft.Question { question }
    }

    @State private var script: OnboardingScript?
    @State private var stage: Stage = .loading
    @State private var lines: [Line] = []
    @State private var answers = OnboardingAnswers()
    @State private var typed = ""
    @State private var picked: [OnboardingValue] = []
    @State private var openAnswer = ""
    @State private var result: OnboardingResult?
    /// Said since the open question, sent with each reply so it's read together. Kept only here.
    @State private var talk: [ConversationTurn] = []
    /// The goal to lead with, once the athlete has said: kept so later replies don't ask again.
    @State private var mainGoal: String?
    @State private var busy = false
    @State private var problem: String?
    @State private var opening: Opening?
    @State private var password = ""
    @FocusState private var typing: Bool

    private var questions: [OnboardingScript.Question] { script?.questions ?? [] }
    private var openIndex: Int { questions.count }

    var body: some View {
        VStack(spacing: 0) {
            header
            // One moment at a time, in the middle of the screen: the coach's question or reply,
            // and the answers to tap. Answering fades it out and the next one in. Something long
            // (a reply with a method in it, or what was heard) scrolls inside the same space.
            GeometryReader { space in
                ScrollViewReader { proxy in
                    ScrollView {
                        ZStack {
                            moment
                                .id(momentID)
                                .transition(fade)
                        }
                        .frame(maxWidth: .infinity, minHeight: space.size.height)
                        .id("top")
                    }
                    .scrollBounceBehavior(.basedOnSize)
                    .scrollDismissesKeyboard(.interactively)
                    .onChange(of: momentID) { _, _ in proxy.scrollTo("top", anchor: .top) }
                }
            }
            composer
        }
        .pageBackground()
        .task { if script == nil { await load() } }
        .sensoryFeedback(.success, trigger: stage == .heard) { _, now in now }
        .onChange(of: momentID) { _, _ in
            if let current = currentCoachLine, stage != .reading {
                AccessibilityNotification.Announcement(current.text).post()
            }
        }
        .fullScreenCover(item: $opening) { opening in
            PlanSetupFlow(startAt: opening.question, onStarted: { await finish() }) { self.opening = nil }
        }
    }

    // MARK: - The moment on screen

    private var header: some View {
        HStack {
            if let back = previousQuestion, !busy {
                Button {
                    rewind(to: back)
                } label: {
                    HStack(spacing: 4) {
                        Image(systemName: "chevron.left").imageScale(.small)
                        Text("Back")
                    }
                }
                .font(Typeface.callout)
                .foregroundStyle(.inkMuted)
                .frame(minHeight: 40)
                .accessibilityHint("Goes back to the last question you answered")
                .transition(.opacity)
            }
            Spacer()
            Button("Use forms instead", action: useForms)
                .font(Typeface.callout)
                .foregroundStyle(.inkMuted)
                .frame(minHeight: 40)
        }
        .padding(.horizontal, Spacing.page)
    }

    /// What the coach said last: the question being asked, or its reply.
    private var currentCoachLine: Line? { lines.last { $0.speaker == .coach } }

    /// What the athlete said just before it, shown small above a reply so the reply has its context.
    private var lastSaid: Line? {
        guard let current = currentCoachLine, let at = lines.firstIndex(of: current), at > 0 else { return nil }
        let before = lines[at - 1]
        guard before.speaker == .athlete else { return nil }
        switch stage {
        case .asking, .open: return before.question == nil ? before : nil  // only when the coach is asking again
        default: return before
        }
    }

    /// The coach's welcome, shown with the first question until something has been answered.
    private var intro: Line? {
        guard lines.count >= 2, lines[0].speaker == .coach, !lines.contains(where: { $0.speaker == .athlete }) else { return nil }
        return lines[0]
    }

    /// The question "Back" returns to: the last one answered.
    private var previousQuestion: Int? {
        lines.last { $0.speaker == .athlete && $0.question != nil }?.question
    }

    /// Changes when a new moment should replace the one on screen.
    private var momentID: String {
        switch stage {
        case .reading: "reading"
        case .loading: "loading"
        case .heard: "heard-\(currentCoachLine?.id.uuidString ?? "")"
        default: currentCoachLine?.id.uuidString ?? "start"
        }
    }

    /// The old moment fades out, then the new one fades in. With Reduce Motion it only fades.
    private var fade: AnyTransition {
        if reduceMotion { return .opacity.animation(Motion.quick) }
        return .asymmetric(
            insertion: .opacity.combined(with: .offset(y: 10)).animation(Motion.standard.delay(0.14)),
            removal: .opacity.combined(with: .offset(y: -10)).animation(Motion.quick)
        )
    }

    /// Short questions sit centred; a longer reply reads better from the left.
    private func isLong(_ text: String) -> Bool { text.count > 160 || text.contains("\n") }

    @ViewBuilder
    private var moment: some View {
        let line = stage == .reading ? nil : currentCoachLine
        let long = line.map { isLong($0.text) || stage == .heard } ?? false
        VStack(alignment: long ? .leading : .center, spacing: Spacing.l) {
            CoachLamp(mood: busy || stage == .reading ? .thinking : .idle, size: 56)
                .frame(maxWidth: .infinity)
            if let said = lastSaid, stage != .reading {
                Button { if let question = said.question { rewind(to: question) } } label: {
                    Text(said.text)
                        .font(Typeface.callout)
                        .foregroundStyle(.inkMuted)
                        .lineLimit(3)
                        .multilineTextAlignment(long ? .leading : .center)
                }
                .buttonStyle(.plain)
                .allowsHitTesting(!busy && said.question != nil)
                .accessibilityLabel("You said: \(said.text)")
                .accessibilityHint(said.question == nil ? "" : "Changes this answer")
            }
            if let intro, stage != .reading {
                Text(intro.text)
                    .font(Typeface.body)
                    .foregroundStyle(.inkMuted)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if stage == .reading {
                Text(script?.modelAvailable == true ? "Reading what you wrote…" : "Reading that…")
                    .font(Typeface.lead)
                    .foregroundStyle(.inkMuted)
            } else if let line {
                VStack(alignment: long ? .leading : .center, spacing: Spacing.s) {
                    Text(line.text)
                        .font(long ? Typeface.lead : Typeface.title2)
                        .multilineTextAlignment(long ? .leading : .center)
                        .fixedSize(horizontal: false, vertical: true)
                    if let detail = line.detail, !detail.isEmpty {
                        Text(detail)
                            .font(Typeface.callout)
                            .foregroundStyle(.inkMuted)
                            .multilineTextAlignment(long ? .leading : .center)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .frame(maxWidth: .infinity, alignment: long ? .leading : .center)
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isHeader)
            }
            if case .asking(let index) = stage, !questions[index].options.isEmpty {
                options(questions[index], index: index)
            }
            if stage == .followUp, let choices = result?.followUp?.options {
                FlowLayout(centered: !long) {
                    ForEach(choices) { choice in
                        Chip(title: choice.label, selected: false) { Task { await choose(choice) } }.disabled(busy)
                    }
                }
                .frame(maxWidth: .infinity, alignment: long ? .leading : .center)
            }
            if stage == .heard, let result {
                OnboardingHeardCard(result: result) { field in Task { await open(at: question(for: field)) } }
            }
            FormAlert(message: problem)
        }
        .padding(.horizontal, Spacing.page)
        .padding(.vertical, Spacing.xl)
        .frame(maxWidth: 560)
    }

    // MARK: - Answering

    @ViewBuilder
    private var composer: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            switch stage {
            case .asking(let index):
                answerControls(questions[index], index: index)
            case .open:
                openControls
            case .heard:
                // What was heard can be answered or corrected in words, as well as by tapping it.
                textBox(placeholder: "Add or correct anything", text: $typed, lines: 1...4) { Task { await sendReply() } }
                Button(busy ? "Saving…" : "See my week") { Task { await open(at: .review) } }
                    .buttonStyle(.primary)
                    .disabled(busy)
                Button("Change what I wrote") { rewind(to: openIndex) }
                    .buttonStyle(.quiet)
                    .frame(maxWidth: .infinity)
            case .blocked(let index):
                blockedControls(at: index)
            case .conversation:
                textBox(placeholder: "Answer, or ask me something", text: $typed, lines: 1...6) { Task { await sendReply() } }
                Button("Show me what you heard", action: showHeard)
                    .buttonStyle(.quiet)
                    .frame(maxWidth: .infinity)
                    .disabled(busy)
            case .followUp:
                // The answers to tap are under the question; words work as well.
                textBox(placeholder: "Or say it in your own words", text: $typed, lines: 1...4) { Task { await sendReply() } }
            case .failed:
                Button("Try again") { Task { await load() } }.buttonStyle(.secondary)
            case .loading, .reading:
                EmptyView()
            }
        }
        .padding(.horizontal, Spacing.page)
        .padding(.vertical, Spacing.m)
    }

    @ViewBuilder
    private func answerControls(_ question: OnboardingScript.Question, index: Int) -> some View {
        textBox(placeholder: question.placeholder ?? "Or type your answer", text: $typed, lines: 1...3) {
            Task { await sendTyped(question, at: index) }
        }
        if question.optional {
            Button("Skip") { record(.text(""), label: "Skip", at: index) }
                .buttonStyle(.quiet)
                .frame(maxWidth: .infinity)
        }
    }

    /// The answers to tap, under the question they answer.
    @ViewBuilder
    private func options(_ question: OnboardingScript.Question, index: Int) -> some View {
        if question.options.contains(where: { $0.detail != nil }) {
            VStack(spacing: Spacing.s) {
                ForEach(question.options, id: \.self) { option in
                    AnswerRow(option: option) { record(option.value, label: option.label, at: index) }.disabled(busy)
                }
            }
        } else if !question.options.isEmpty {
            FlowLayout(centered: true) {
                ForEach(question.options, id: \.self) { option in
                    Chip(title: option.label, selected: picked.contains(option.value)) {
                        if question.multiple { toggle(option.value) } else { record(option.value, label: option.label, at: index) }
                    }
                    .disabled(busy)
                }
            }
            .frame(maxWidth: .infinity)
            if question.multiple {
                Button("Done") { recordPicked(question, at: index) }
                    .buttonStyle(.primary)
                    .disabled(picked.isEmpty || busy)
            }
        }
    }

    private var openControls: some View {
        VStack(spacing: Spacing.s) {
            textBox(placeholder: script?.openQuestion.placeholder ?? "In your own words", text: $openAnswer, lines: 3...8) {
                Task { await sendOpen() }
            }
            Button("Skip this") { openAnswer = ""; Task { await sendOpen() } }
                .buttonStyle(.quiet)
        }
    }

    private func textBox(placeholder: String, text: Binding<String>, lines: ClosedRange<Int>, send: @escaping () -> Void) -> some View {
        HStack(alignment: .bottom, spacing: Spacing.s) {
            TextField(placeholder, text: text, axis: .vertical)
                .lineLimit(lines)
                .focused($typing)
                .submitLabel(.send)
                .onSubmit(send)
                .padding(.vertical, Spacing.m)
            Button(action: send) {
                Image(systemName: "arrow.up").font(.system(size: 16, weight: .semibold)).foregroundStyle(Color.onCream)
                    .frame(width: 36, height: 36).background(Color.cream, in: .circle)
            }
            .buttonStyle(.plain)
            .disabled(busy || text.wrappedValue.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            .opacity(text.wrappedValue.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? 0.4 : 1)
            .padding(.bottom, Spacing.s)
            .accessibilityLabel("Send")
        }
        .padding(.leading, Spacing.l)
        .padding(.trailing, Spacing.s)
        .overlay(RoundedRectangle(cornerRadius: Metrics.cardRadius).stroke(Color.white.opacity(0.28), lineWidth: 1))
    }

    @ViewBuilder
    private func blockedControls(at index: Int) -> some View {
        Button("That's not my age") { rewind(to: index) }
            .buttonStyle(.secondary)
        Text("Your account was made a moment ago. Delete it here, with the password you chose, and nothing about you stays on Baseline.")
            .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        SecureField("Password", text: $password)
            .textContentType(.password)
            .padding(Spacing.m)
            .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.inkFaint, lineWidth: 1))
        Button(busy ? "Deleting…" : "Delete my account") { Task { await deleteAccount() } }
            .buttonStyle(.destructive)
            .disabled(password.isEmpty || busy)
        Button("Log out") { Task { await session.logOut() } }
            .buttonStyle(.quiet)
            .frame(maxWidth: .infinity)
    }

    // MARK: - The conversation

    private func load() async {
        problem = nil
        stage = .loading
        do {
            let loaded = try await session.onboardingScript()
            script = loaded
            lines = [Line(speaker: .coach, text: loaded.intro)]
            ask(next(after: -1))
        } catch {
            stage = .failed((error as? APIError ?? .unreachable).errorDescription ?? "")
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    /// The next question that applies after `index`, or the open question.
    private func next(after index: Int) -> Int {
        var candidate = index + 1
        while candidate < questions.count && !answers.asks(questions[candidate]) { candidate += 1 }
        return candidate
    }

    private func ask(_ index: Int) {
        typed = ""
        picked = []
        withAnimation(reduceMotion ? nil : Motion.standard) {
            if index >= questions.count, let open = script?.openQuestion {
                lines.append(Line(speaker: .coach, text: OnboardingText.fill(open.prompt, name: answers.name),
                                  detail: [open.detail, open.note].compactMap { $0 }.joined(separator: " ")))
                stage = .open
            } else {
                let question = questions[index]
                lines.append(Line(speaker: .coach, text: OnboardingText.fill(question.prompt, name: answers.name), detail: question.detail))
                stage = .asking(index)
            }
        }
    }

    /// `typed` keeps the keyboard up when the next question is one to type, since Return ends editing.
    private func record(_ value: OnboardingValue, label: String, at index: Int, typed: Bool = false) {
        problem = nil
        answers.set(questions[index].key, value)
        withAnimation(reduceMotion ? nil : Motion.standard) {
            lines.append(Line(speaker: .athlete, text: label, question: index))
        }
        let following = next(after: index)
        ask(following)
        if typed && (following >= questions.count || questions[following].options.isEmpty) {
            Task { @MainActor in
                try? await Task.sleep(for: .milliseconds(80))
                typing = true
            }
        } else {
            typing = false
        }
    }

    private func toggle(_ value: OnboardingValue) {
        withAnimation(reduceMotion ? nil : Motion.quick) {
            if let at = picked.firstIndex(of: value) { picked.remove(at: at) } else { picked.append(value) }
        }
    }

    private func recordPicked(_ question: OnboardingScript.Question, at index: Int) {
        let chosen = question.options.filter { picked.contains($0.value) }
        let numbers = chosen.compactMap(\.value.number), texts = chosen.compactMap(\.value.text)
        let value: OnboardingValue = numbers.count == chosen.count ? .numbers(numbers) : .texts(texts)
        record(value, label: chosen.map(\.label).joined(separator: ", "), at: index)
    }

    private func sendTyped(_ question: OnboardingScript.Question, at index: Int) async {
        let words = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty, !busy else { return }
        busy = true
        problem = nil
        defer { busy = false }
        do {
            let reading = try await session.readOnboardingAnswer(key: question.key, text: words, days: answers.days)
            if reading.blocked == true {
                typed = ""
                withAnimation(reduceMotion ? nil : Motion.standard) {
                    lines.append(Line(speaker: .athlete, text: words, question: index))
                    lines.append(Line(speaker: .coach, text: reading.message ?? ""))
                    stage = .blocked(index)
                }
                typing = false
            } else if reading.ok {
                record(reading.value ?? .none, label: reading.label ?? words, at: index, typed: true)
            } else {
                typed = ""
                withAnimation(reduceMotion ? nil : Motion.standard) {
                    lines.append(Line(speaker: .athlete, text: words))
                    lines.append(Line(speaker: .coach, text: reading.askAgain ?? "Could you say that another way?"))
                }
                Task { @MainActor in
                    try? await Task.sleep(for: .milliseconds(80))
                    typing = true  // they were typing, and Return ended editing
                }
            }
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    private func sendOpen() async {
        guard !busy else { return }
        let words = openAnswer.trimmingCharacters(in: .whitespacesAndNewlines)
        talk = []
        mainGoal = nil
        await say(words, shown: words.isEmpty ? "Skip" : words, question: openIndex)
    }

    /// A reply to the coach's question, or "which leads?" answered in words.
    private func sendReply() async {
        let words = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty, !busy else { return }
        typed = ""
        await say(words, shown: words)
    }

    private func choose(_ choice: OnboardingResult.Choice) async {
        guard !busy else { return }
        await say(choice.label, shown: choice.label, choice: choice.value)
    }

    /// The summary came with the coach's question, so it shows without asking the server again.
    private func showHeard() {
        guard result?.input != nil, !busy else { return }
        typing = false
        typed = ""
        withAnimation(reduceMotion ? nil : Motion.standard) {
            lines.append(Line(speaker: .athlete, text: "Show me what you heard"))
            stage = .heard
        }
    }

    /// Sends what the athlete said with everything said before it, and shows the coach's reply.
    /// If it doesn't arrive, their words go back in the box and nothing else changes.
    private func say(_ words: String, shown: String, question: Int? = nil, choice: String? = nil) async {
        let before = stage
        let answeringWhichLeads = result?.status == "choose_main"
        let line = Line(speaker: .athlete, text: shown, question: question)
        typing = false
        withAnimation(reduceMotion ? nil : Motion.standard) {
            lines.append(line)
            stage = .reading
        }
        busy = true
        problem = nil
        defer { busy = false }
        do {
            let reading = try await session.interpretOnboarding(answers, text: words, mainGoal: choice ?? mainGoal, history: talk)
            if !words.isEmpty { talk.append(ConversationTurn(role: .athlete, text: words)) }
            talk.append(ConversationTurn(role: .coach, text: reading.reply))
            // "Which leads?" answered in words is read once; the goal it settled on is kept from here.
            if let choice {
                mainGoal = choice
            } else if answeringWhichLeads, let lead = reading.input?.goals.first(where: { $0.role == "primary" }) {
                mainGoal = "\(lead.sport):\(lead.kind)"
            }
            withAnimation(reduceMotion ? nil : Motion.standard) {
                result = reading
                lines.append(Line(speaker: .coach, text: reading.reply))
                stage = switch reading.status {
                case "ready": .heard
                case "conversation": .conversation
                default: .followUp
                }
            }
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
            withAnimation(reduceMotion ? nil : Motion.standard) {
                lines.removeAll { $0.id == line.id }
                if question == nil && choice == nil { typed = words }
                stage = before
            }
        }
    }

    /// Back to a question: everything after it is asked again. The open answer is kept to edit.
    private func rewind(to index: Int) {
        guard !busy, script != nil else { return }
        let keep = lines.firstIndex { $0.speaker == .athlete && $0.question == index } ?? lines.count
        withAnimation(reduceMotion ? nil : Motion.standard) {
            lines.removeSubrange(keep...)
            result = nil
            talk = []
            mainGoal = nil
            problem = nil
            if index >= questions.count {
                stage = .open
            } else {
                for question in questions[index...] { answers.clear(question.key) }
                typed = ""
                picked = []
                stage = .asking(index)
            }
        }
    }

    // MARK: - Saving

    private func question(for field: String?) -> PlanDraft.Question {
        switch field {
        case "goals": .goal
        case "days", "longest_session_minutes": .time
        default: .review
        }
    }

    /// Saves what they confirmed, then opens the setup flow at that question, or at the week.
    private func open(at question: PlanDraft.Question) async {
        guard let result, let profile = result.profile, let setup = result.input, !busy else { return }
        busy = true
        problem = nil
        defer { busy = false }
        do {
            try await session.saveOnboarding(profile: profile, setup: setup)
            // The age goes to the measurements on this phone, never to the server.
            if let age = answers.age {
                measurements.suggestedBirthYear = Calendar.current.component(.year, from: .now) - age
            }
            opening = Opening(question: question)
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    /// The plan has started: setup is done, and the app moves on to the main tabs.
    private func finish() async {
        do {
            try await session.completeSetup()
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    private func deleteAccount() async {
        busy = true
        problem = nil
        defer { busy = false }
        do {
            try await session.deleteAccount(password: password)
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }
}

/// An answer with a line explaining it, such as "Just starting" and "New, or back after a long break".
private struct AnswerRow: View {
    let option: OnboardingScript.Option
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: 2) {
                Text(option.label).font(Typeface.body)
                if let detail = option.detail {
                    Text(detail).font(Typeface.callout).foregroundStyle(.inkMuted)
                }
            }
            .frame(maxWidth: .infinity, minHeight: Metrics.touch, alignment: .leading)
            .padding(.horizontal, Spacing.m)
            .padding(.vertical, Spacing.s)
            .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.chipBorder, lineWidth: 1))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }
}
