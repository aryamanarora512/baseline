import Foundation
import SwiftUI
import Testing
@testable import Baseline

/// Setup, proposal, plan, and Today responses, recorded from the real API with a
/// throwaway athlete, and the rules of the answers while building a plan.
struct PlanTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: Token.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    private func setupState(_ name: String = "training-setup-saved") throws -> TrainingSetupState {
        try APIClient.decoder.decode(TrainingSetupState.self, from: fixture(name))
    }

    @Test func aNewSetupIsASuggestionNotASavedChoice() throws {
        let state = try setupState("training-setup-new")
        #expect(!state.saved)
        #expect(state.goalOptions.count == 5)
    }

    @Test func savedAnswersComeBackIntoTheDraft() throws {
        let draft = PlanDraft(from: try setupState())
        #expect(draft.sports == ["running", "strength", "cycling"])
        #expect(draft.mainGoal?.label == "Run faster")
        #expect(draft.improving == "strength")
        #expect(draft.days.count == 7)
        #expect(draft.timeOfDay == "morning")
        #expect(draft.weeklyMinutes == 300)
    }

    @Test func draftBecomesOneMainGoalAndOneSecondary() throws {
        let input = try #require(PlanDraft(from: try setupState()).input)
        #expect(input.goals.filter { $0.role == "primary" }.map(\.sport) == ["running"])
        #expect(input.goals.filter { $0.role == "secondary" }.map(\.sport) == ["strength"])
        let maintained = try #require(input.goals.first { $0.role == "maintain" })
        #expect(maintained.sport == "cycling")
        #expect(maintained.kind == "")
    }

    @Test func removingASportClearsWhatDependedOnIt() throws {
        var draft = PlanDraft(from: try setupState())
        draft.toggle(sport: "strength")
        #expect(draft.improving == nil)
        draft.toggle(sport: "running")
        #expect(draft.mainGoal == nil)
        #expect(draft.input == nil)
        #expect(!draft.canContinue(from: .goal))
    }

    @Test func onlyQuestionsThatApplyAreAsked() {
        var draft = PlanDraft()
        draft.toggle(sport: "running")
        #expect(draft.questions == [.sports, .goal, .experience, .time, .review])
        draft.toggle(sport: "strength")
        #expect(draft.questions == [.sports, .goal, .others, .experience, .time, .equipment, .review])
    }

    @Test func aPlanNeedsASportAGoalAndADay() {
        var draft = PlanDraft()
        #expect(!draft.canContinue(from: .sports))
        #expect(!draft.canContinue(from: .goal))
        #expect(!draft.canContinue(from: .time))
        draft.toggle(sport: "running")
        draft.days = [2]
        #expect(draft.canContinue(from: .sports))
        #expect(draft.canContinue(from: .time))
    }

    @Test func notSureIsLeftOutForTheServerToResolve() throws {
        var draft = PlanDraft(from: try setupState())
        draft.recent = nil
        let input = try #require(draft.input)
        let json = String(decoding: try APIClient.encoder.encode(input), as: UTF8.self)
        #expect(!json.contains("recent_sessions_per_week"))
        #expect(json.contains("\"weekly_minutes\":300"))
        #expect(json.contains("\"time_of_day\":\"morning\""))
    }

    @Test func proposalHasAWeekWithinBudgetAndSavesNothingYet() throws {
        let proposal = try APIClient.decoder.decode(PlanProposal.self, from: fixture("plan-proposal"))
        #expect(proposal.status == "ready")
        #expect(!proposal.days.isEmpty)
        #expect(!proposal.assumptions.isEmpty)
        for day in proposal.days {
            #expect(day.session.id == nil)
            #expect(day.session.state == nil)
        }
    }

    @Test func runsAndRidesHaveStructureAndLiftsHaveExercises() throws {
        let proposal = try APIClient.decoder.decode(PlanProposal.self, from: fixture("plan-proposal"))
        for day in proposal.days {
            if day.session.sport == "strength" {
                #expect(!day.session.exercises.isEmpty)
                #expect(day.session.segments.isEmpty)
            } else {
                #expect(!day.session.segments.isEmpty)
                #expect(day.session.segments.reduce(0) { $0 + $1.minutes } == day.session.minutes)
            }
        }
    }

    @Test func liftTargetsComeFromLoggedSetsAndNeverGetInvented() throws {
        let proposal = try APIClient.decoder.decode(PlanProposal.self, from: fixture("plan-proposal"))
        let exercises = proposal.days.flatMap(\.session.exercises)
        // A runner's lifting is the heavier 4–6 rep session, so 190 × 7 becomes 200 × 5.
        #expect(exercises.first { $0.key == "squat" }?.target == "Squat 200 × 5")
        #expect(exercises.first { $0.key == "squat" }?.reps == "4–6")
        #expect(exercises.first { $0.key == "romanian_deadlift" }?.target == nil)
    }

    @Test func aWeekAlwaysHasSevenDays() throws {
        let state = try APIClient.decoder.decode(PlanWeekState.self, from: fixture("plan-week"))
        let week = try #require(state.week)
        #expect(state.status == "ready")
        #expect(week.days.count == 7)
        #expect(week.days.filter(\.isToday).count == 1)
        #expect(week.previous == nil)
        #expect(week.next != nil)
    }

    @Test func dayNumbersHaveNoLeadingZero() {
        let day = PlanWeekState.Day(date: "2026-11-05", weekday: 3, name: "Thursday", isToday: false, blocked: false, limitMinutes: nil, sessions: [])
        #expect(day.dayNumber == "5")
        let later = PlanWeekState.Day(date: "2026-11-30", weekday: 0, name: "Monday", isToday: false, blocked: false, limitMinutes: nil, sessions: [])
        #expect(later.dayNumber == "30")
    }

    @Test func theLastWeekIsLighter() throws {
        let state = try APIClient.decoder.decode(PlanWeekState.self, from: fixture("plan-week-recovery"))
        let week = try #require(state.week)
        #expect(week.recoveryWeek)
        #expect(week.days.flatMap(\.sessions).allSatisfy { $0.intensity != "hard" })
    }

    @Test func todayDecodes() throws {
        let today = try APIClient.decoder.decode(TodayState.self, from: fixture("today"))
        #expect(today.status == "ready")
        #expect(today.dateLabel == "Saturday, November 7")  // sentence case, not a shouted eyebrow
        #expect(["day", "night"].contains(today.mode))
        #expect(today.sessions.count + today.upcoming.count > 0)
        #expect(today.primaryGoal?.label == "Run faster")
    }

    @Test func repeatsCollapseInAFullSession() {
        let on = PlanSegment(label: "Quick", minutes: 2, effort: 4, cue: "c", target: nil)
        let off = PlanSegment(label: "Recover", minutes: 2, effort: 1, cue: "c", target: nil)
        let warm = PlanSegment(label: "Warm up", minutes: 10, effort: 2, cue: "c", target: nil)
        let blocks = PlanSegment.grouped([warm, on, off, on, off, on, off])
        #expect(blocks.map(\.segment.label) == ["Warm up", "Quick", "Recover"])
        #expect(blocks.map(\.count) == [1, 3, 3])
    }

    @MainActor @Test func onlyHardBlocksAreCoral() {
        #expect(WorkoutShape.color(effort: 4) == Color.chartLine)
        #expect(WorkoutShape.color(effort: 2) != Color.chartLine)
    }

    @Test func aRestDayIsGreetedAsARestDay() throws {
        let today = try APIClient.decoder.decode(TodayState.self, from: fixture("today"))
        #expect(today.sessions.isEmpty)
        let lines = TodayGreeting.candidates(for: today)
        #expect(lines.allSatisfy { !$0.contains("crush") && !$0.contains("Done for today") })
        #expect(lines.map { TodayGreeting.fill($0, name: "Sam") }.contains(TodayGreeting.line(for: today, name: "Sam")))
    }

    @Test func theGreetingHoldsStillThroughTheDay() throws {
        let today = try APIClient.decoder.decode(TodayState.self, from: fixture("today"))
        #expect(TodayGreeting.line(for: today, name: "Sam") == TodayGreeting.line(for: today, name: "Sam"))
    }

    @Test func markingDoneMovesTheGreetingOn() throws {
        var today = try APIClient.decoder.decode(TodayState.self, from: fixture("today"))
        var session = try #require(today.upcoming.first)
        session.state = "today"
        session.intensity = "hard"
        today.sessions = [session]
        #expect(TodayGreeting.candidates(for: today).contains("You're going to crush it today{, name}."))
        today.sessions[0].state = "completed"
        let done = TodayGreeting.candidates(for: today)
        #expect(done.contains("Done for today. Nice work{, name}."))
        #expect(!done.contains("You're going to crush it today{, name}."))
    }

    @Test func theGreetingReadsWithOrWithoutAName() {
        #expect(TodayGreeting.fill("Good work today{, name}. Rest up.", name: "Sam") == "Good work today, Sam. Rest up.")
        #expect(TodayGreeting.fill("Good work today{, name}. Rest up.", name: nil) == "Good work today. Rest up.")
        #expect(TodayGreeting.firstName("Sam Rivers") == "Sam")
        #expect(TodayGreeting.firstName("") == nil)
        #expect(TodayGreeting.firstName(nil) == nil)
    }
}

private final class Token {}

/// The coach and goal-first Progress, recorded from the real API with a throwaway athlete.
struct CoachChatTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: CoachToken.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    @Test func aProposalHasABeforeAndAnAfter() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-proposal"))
        let proposal = try #require(reply.proposal)
        #expect(proposal.status == "pending")
        #expect(proposal.days.count == 7)
        #expect(!proposal.changes.isEmpty)
        #expect(proposal.before.map(\.id).contains(proposal.changes[0].sessionId))
        #expect(!proposal.explanation.isEmpty)
    }

    @Test func aChangeNeverAddsTime() throws {
        let proposal = try #require(try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-proposal")).proposal)
        let before = proposal.before.reduce(0) { $0 + $1.minutes }
        let after = proposal.after.reduce(0) { $0 + $1.minutes }
        #expect(after <= before)
    }

    @Test func anAnswerHasNoProposal() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-answer"))
        #expect(reply.proposal == nil)
        #expect(reply.reply.contains("Next"))
    }

    @Test func aMessageCarriesTheConversationBeforeIt() throws {
        let earlier = (1...7).flatMap { n in
            [ConversationTurn(role: .athlete, text: "Question \(n)"), ConversationTurn(role: .coach, text: "Answer \(n)")]
        }
        let message = CoachMessage(text: "And the run?", context: nil, history: Array(earlier.suffix(ConversationTurn.limit)))
        let body = try #require(try JSONSerialization.jsonObject(with: APIClient.encoder.encode(message)) as? [String: Any])
        let sent = try #require(body["history"] as? [[String: String]])
        #expect(sent.count == 10, "the most the server reads")
        #expect(sent.first == ["role": "athlete", "text": "Question 3"] && sent.last == ["role": "coach", "text": "Answer 7"])
        #expect(body["text"] as? String == "And the run?")
    }

    @Test func aKnowledgeAnswerCarriesItsSources() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-knowledge"))
        #expect(reply.proposal == nil && reply.draft == nil)
        let sources = try #require(reply.sources)
        #expect(!sources.isEmpty)
        #expect(sources.allSatisfy { $0.url.hasPrefix("https://pubmed.ncbi.nlm.nih.gov/") && !$0.reviewed })
    }

    @Test func aConversationReplyCitesPapersAndPagesOfTheCoachsDocuments() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-guided"))
        let sources = try #require(reply.sources)
        let pages = sources.filter(\.isDocument)
        #expect(pages.count == 1)
        #expect(pages.first?.title == "Test coaching notes" && pages.first?.year == nil && pages.first?.url.isEmpty == true)
        #expect(sources.filter { !$0.isDocument }.allSatisfy { $0.url.hasPrefix("https://pubmed.ncbi.nlm.nih.gov/") && $0.year != nil })
        #expect(Set(sources.map(\.id)).count == sources.count, "each source can be listed once")
    }

    @Test func aPlanFromOneSentenceDecodesAsADraftToReview() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-draft"))
        #expect(reply.action == "review_plan")
        let draft = try #require(reply.draft)
        #expect(draft.input.weeklyMinutes == 240)
        #expect(draft.input.goals.first == SetupGoal(sport: "cycling", role: "primary", kind: "faster"))
        #expect(draft.proposal.status == "ready")
        #expect(!draft.proposal.days.isEmpty && !draft.reasons.isEmpty)
    }

    @Test func howAmIDoingDecodesAsAReportToDraw() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-report"))
        #expect(reply.topic == "progress")
        let report = try #require(reply.report)
        #expect(report.block?.weeks.count == report.block?.of)
        #expect(!report.volume.entries.isEmpty)
        #expect(Set(report.volume.entries.map(\.sport)).isSubset(of: Set(report.volume.sports)))
        #expect(!report.goals.isEmpty)
    }

    @Test func aDesignedWorkoutIsASessionToLookAt() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-workout"))
        let workout = try #require(reply.workout)
        #expect(workout.templateKey == "ride_threshold")
        #expect(workout.minutes == 60)
        #expect(workout.segments.reduce(0) { $0 + $1.minutes } == 60)
        #expect(reply.proposal == nil)
    }

    @Test func aRoutineIsFifteenMinutesWithItsSources() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-routine"))
        let routine = try #require(reply.routine)
        #expect(routine.steps.reduce(0) { $0 + $1.minutes } == routine.minutes)
        #expect(reply.sources?.isEmpty == false)
    }

    @Test func aReadinessReplyHasItsOwnWordsAndAProposal() throws {
        let reply = try APIClient.decoder.decode(CoachReply.self, from: fixture("coach-reply-readiness"))
        let proposal = try #require(reply.proposal)
        #expect(reply.reply != proposal.explanation)
        #expect(proposal.changes.first?.tag == "Easier")
        #expect(reply.suggestions.contains("Show me the recovery routine"))
    }

    @Test func statusDecodes() throws {
        let status = try APIClient.decoder.decode(CoachStatus.self, from: fixture("coach-status"))
        #expect(status.hasPlan)
        #expect(!status.suggestions.isEmpty)
    }

    @Test func goalsComeWithAVerdictAndABlock() throws {
        let state = try APIClient.decoder.decode(GoalProgressState.self, from: fixture("goal-progress"))
        #expect(state.status == "ready")
        #expect(state.goals.first?.role == "primary")
        let block = try #require(state.block)
        #expect(block.weeks.count == block.of)
        #expect(block.weeks.contains { $0.current })
        for goal in state.goals {
            #expect(!goal.verdictLabel.isEmpty)
        }
    }

    @Test func tagsNameEachKindOfChange() {
        let line = { (kind: String) in CoachProposal.Line(sessionId: 1, kind: kind, title: "t", detail: "d").tag }
        #expect(line("moved") == "Moved")
        #expect(line("shortened") == "Shorter")
        #expect(line("eased") == "Easier")
        #expect(line("dropped") == "Dropped")
    }

    @Test func theLegendSummarisesRepeats() {
        let warm = PlanSegment(label: "Warm-up", minutes: 10, effort: 2, cue: "c", target: nil)
        let on = PlanSegment(label: "Quick", minutes: 2, effort: 4, cue: "c", target: nil)
        let off = PlanSegment(label: "Recover", minutes: 2, effort: 1, cue: "c", target: nil)
        let steady = PlanSegment(label: "Steady", minutes: 30, effort: 2, cue: "c", target: nil)
        let cool = PlanSegment(label: "Cool-down", minutes: 5, effort: 1, cue: "c", target: nil)
        #expect(PlanSegment.legend([warm, on, off, on, off, cool]) == ["Warm-up", "Work / Recovery", "Cool-down"])
        #expect(PlanSegment.legend([warm, steady, cool]) == ["Warm-up", "Steady", "Cool-down"])
    }

    @MainActor @Test func blockWidthsAddUpToTheSpace() {
        let segments = (0..<9).map { PlanSegment(label: "\($0)", minutes: 5, effort: 2, cue: "c", target: nil) }
        let frames = WorkoutShape.blockFrames(segments: segments, width: 300)
        #expect(frames.count == 9)
        let last = frames[frames.count - 1]
        #expect(abs(last.maxX - 300) < 0.5)
    }

    @Test func thePathCoversEveryDayOfTheBlockOnce() throws {
        let today = try APIClient.decoder.decode(TodayState.self, from: fixture("today"))
        let block = try #require(today.block)
        #expect(today.path.count == block.of * 7)
        #expect(today.path.filter(\.isToday).count == 1)
        #expect(Set(today.path.map(\.date)).count == today.path.count)
        #expect(Set(today.path.map(\.week)) == Set(1...block.of))
        #expect(today.path.contains { $0.height == 1 })
    }

    @Test func aPathDayIsRealOrItIsEmpty() throws {
        let today = try APIClient.decoder.decode(TodayState.self, from: fixture("today"))
        for day in today.path {
            if day.state == "rest" || day.state == "before_plan" {
                #expect(day.title == nil)
                #expect(day.height == 0)
            }
            if day.state == "upcoming" {
                #expect(day.session?.id != nil)
            }
        }
    }

    @Test func theInsightIsShortAndAboutAGoal() throws {
        let today = try APIClient.decoder.decode(TodayState.self, from: fixture("today"))
        let insight = try #require(today.insight)
        #expect(insight.text.split(separator: " ").count < 20)
        #expect(!insight.goalLabel.isEmpty)
    }

    @Test func eachDaySitsInItsOwnColumnAndRestIsOnTheLine() {
        let layout = PathLayout(pageWidth: 350)
        #expect(layout.point(index: 0, height: 0).x == 25)
        #expect(layout.point(index: 7, height: 0).x == 375)
        #expect(layout.point(index: 3, height: 0).y == PathLayout.lineY)
        #expect(layout.point(index: 3, height: 1).y == PathLayout.lineY - PathLayout.rise)
        #expect(layout.point(index: 3, height: 1).y >= 0)
    }

    @Test func theCurveNeverDipsBelowTheLine() {
        let layout = PathLayout(pageWidth: 350)
        let points = [0.0, 1.0, 0.0, 0.6, 0.0].enumerated().map { layout.point(index: $0.offset, height: $0.element) }
        let path = PathCurve(points: points, lowest: PathLayout.lineY).path(in: .zero)
        #expect(path.boundingRect.maxY <= PathLayout.lineY + 0.5)
        #expect(!path.isEmpty)
    }

    @MainActor @Test func theMoonIsEmptyWhenNew() {
        #expect(MoonLight(phase: 0).path(in: CGRect(x: 0, y: 0, width: 100, height: 100)).isEmpty)
        #expect(!MoonLight(phase: 0.5).path(in: CGRect(x: 0, y: 0, width: 100, height: 100)).isEmpty)
    }
}

private final class CoachToken {}
