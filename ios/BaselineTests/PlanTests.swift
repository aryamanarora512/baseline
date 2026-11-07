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
        #expect(exercises.first { $0.key == "squat" }?.target == "Squat 190 × 8")
        #expect(exercises.first { $0.key == "bench_press" }?.target == nil)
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
        #expect(today.greeting.contains("Sam"))
        #expect(today.dateLabel == today.dateLabel.uppercased())
        #expect(["day", "night"].contains(today.mode))
        #expect(today.sessions.count + today.upcoming.count > 0)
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

    @MainActor @Test func theMoonIsEmptyWhenNew() {
        #expect(MoonLight(phase: 0).path(in: CGRect(x: 0, y: 0, width: 100, height: 100)).isEmpty)
        #expect(!MoonLight(phase: 0.5).path(in: CGRect(x: 0, y: 0, width: 100, height: 100)).isEmpty)
    }
}

private final class CoachToken {}
