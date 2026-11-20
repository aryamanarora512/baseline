import Foundation
import Testing
@testable import Baseline

/// The first conversation, against responses recorded from the server's onboarding code.
struct OnboardingTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: Token.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    private func decode<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
        try APIClient.decoder.decode(type, from: fixture(name))
    }

    @Test func theScriptDecodesWithEveryKindOfAnswer() throws {
        let script = try decode(OnboardingScript.self, "onboarding-script")
        #expect(script.questions.map(\.key) == ["name", "age", "sports", "experience", "sessions", "days", "time", "equipment"])
        let sessions = try #require(script.questions.first { $0.key == "sessions" })
        #expect(sessions.options.last?.value == OnboardingValue.none)
        #expect(sessions.options.first?.value == .number(0))
        let days = try #require(script.questions.first { $0.key == "days" })
        #expect(days.multiple && days.options.map(\.value) == (0...6).map(OnboardingValue.number))
        #expect(script.questions.first?.optional == true)
        #expect(script.openQuestion.options.isEmpty)
        #expect(script.openQuestion.note?.contains("isn't running") == true)
        #expect(script.modelAvailable == false)
    }

    @Test func liftingIsAskedAboutOnlyWhenTheyLift() throws {
        let script = try decode(OnboardingScript.self, "onboarding-script")
        let equipment = try #require(script.questions.first { $0.key == "equipment" })
        var answers = OnboardingAnswers()
        answers.set("sports", .texts(["running"]))
        #expect(!answers.asks(equipment))
        answers.set("sports", .texts(["running", "strength"]))
        #expect(answers.asks(equipment))
    }

    @Test func typedAnswersDecode() throws {
        let days = try decode(OnboardingTypedAnswer.self, "onboarding-answer-days")
        #expect(days.ok && days.value == .numbers([0, 1, 3, 4]))
        let unsure = try decode(OnboardingTypedAnswer.self, "onboarding-answer-sessions")
        #expect(unsure.ok && unsure.value == nil && unsure.label == "Not sure")
        let again = try decode(OnboardingTypedAnswer.self, "onboarding-answer-again")
        #expect(!again.ok && again.askAgain?.isEmpty == false)
        let blocked = try decode(OnboardingTypedAnswer.self, "onboarding-answer-blocked")
        #expect(blocked.blocked == true && blocked.message?.contains("13 and over") == true)
    }

    @Test func aReadySetupKeepsTheRaceDayAndTheirWords() throws {
        let result = try decode(OnboardingResult.self, "onboarding-ready")
        #expect(result.status == "ready")
        let input = try #require(result.input)
        #expect(input.goals.first == SetupGoal(sport: "running", role: "primary", kind: "further", targetDate: "2027-07-12"))
        #expect(input.days.map(\.weekday) == [1, 2, 3, 5, 6])
        #expect(result.heard.first?.quote == "Training for Ironman 70.3 Lake Placid on July 12")
        #expect(result.heard.contains { $0.field == "days" })
        #expect(result.safety?.urgent == false)
        let profile = try #require(result.profile)
        #expect(profile.additionalSports.compactMap(Sport.init(rawValue:)) == [.cycling, .strength, .triathlon])
    }

    @Test func theRaceDayIsSentBackWhenTheSetupIsSaved() throws {
        let input = try #require(try decode(OnboardingResult.self, "onboarding-ready").input)
        let body = try #require(try JSONSerialization.jsonObject(with: APIClient.encoder.encode(input)) as? [String: Any])
        let goals = try #require(body["goals"] as? [[String: Any]])
        #expect(goals.first?["target_date"] as? String == "2027-07-12")
        #expect(goals.dropFirst().allSatisfy { $0["target_date"] == nil })
    }

    @Test func twoGoalsAskWhichMattersMost() throws {
        let result = try decode(OnboardingResult.self, "onboarding-choose-main")
        #expect(result.status == "choose_main" && result.input == nil)
        #expect(Set(result.followUp?.options.map(\.value) ?? []) == ["strength:stronger", "running:faster"])
    }

    @Test func theCoachCanAskWithTheSummaryAlreadyThere() throws {
        let result = try decode(OnboardingResult.self, "onboarding-conversation")
        #expect(result.status == "conversation" && result.followUp == nil)
        #expect(result.replyBy != nil && result.reply.contains("?"))
        // "Show me what you heard" uses this, without asking the server again.
        let input = try #require(result.input)
        #expect(input.goals.map(\.role) == ["primary", "secondary"])
        #expect(result.heard.first?.topic == "race")
    }

    @Test func aReplyCarriesWhatWasSaidBeforeIt() throws {
        let history = [ConversationTurn(role: .athlete, text: "A sub-4:30 Ironman bike split and a 2:50 marathon"),
                       ConversationTurn(role: .coach, text: "Which race, and when?")]
        let request = OnboardingInterpretRequest(answers: OnboardingAnswers(), text: "Lake Placid on July 26", mainGoal: nil, history: history)
        let body = try #require(try JSONSerialization.jsonObject(with: APIClient.encoder.encode(request)) as? [String: Any])
        #expect(body["text"] as? String == "Lake Placid on July 26")
        let sent = try #require(body["history"] as? [[String: String]])
        #expect(sent == [["role": "athlete", "text": "A sub-4:30 Ironman bike split and a 2:50 marathon"],
                         ["role": "coach", "text": "Which race, and when?"]])
    }

    @Test func answersAreSentInTheServersTerms() throws {
        var answers = OnboardingAnswers()
        answers.set("sports", .texts(["cycling"]))
        answers.set("sessions", .number(3))
        answers.set("time", .number(300))
        answers.set("days", .numbers([5, 0, 2]))
        let request = OnboardingInterpretRequest(answers: answers, text: "Ride further", mainGoal: "cycling:further")
        let body = try #require(try JSONSerialization.jsonObject(with: APIClient.encoder.encode(request)) as? [String: Any])
        #expect(body["main_goal"] as? String == "cycling:further")
        let sent = try #require(body["answers"] as? [String: Any])
        #expect(sent["recent_sessions_per_week"] as? Int == 3)
        #expect(sent["weekly_minutes"] as? Int == 300)
        #expect(sent["days"] as? [Int] == [0, 2, 5])
        #expect(sent["age"] == nil)  // not given, so the server reads it as unknown
    }

    @Test func goingBackClearsAnAnswer() {
        var answers = OnboardingAnswers()
        answers.set("sessions", .number(4))
        answers.set("sessions", .none)
        #expect(answers.recentSessionsPerWeek == nil)
        answers.set("time", .number(240))
        answers.clear("time")
        #expect(answers.weeklyMinutes == 0)
    }

    @Test func promptsFillTheNameOrDropIt() {
        #expect(OnboardingText.fill("Good to meet you{, name}. How old are you?", name: "Sam") == "Good to meet you, Sam. How old are you?")
        #expect(OnboardingText.fill("Good to meet you{, name}. How old are you?", name: "") == "Good to meet you. How old are you?")
    }

    @Test func finishedSetupWinsEvenWithoutAName() {
        var profile = Profile(displayName: "", timeZone: "UTC", distanceUnit: .km, weightUnit: .kg, swimUnit: .m, weekStart: .monday,
                              goal: "", primarySport: "running", additionalSports: [], powerliftingEmphasis: false,
                              setupComplete: false, views: [])
        #expect(profile.pendingSetupStep == .profile)
        profile.setupComplete = true
        #expect(profile.pendingSetupStep == nil)
    }

    @Test func unitsAndTheWeekComeFromThePhone() {
        var sundays = Calendar(identifier: .gregorian)
        sundays.firstWeekday = 1
        let us = ProfileChanges.deviceDefaults(locale: Locale(identifier: "en_US"), calendar: sundays, timeZone: TimeZone(identifier: "America/New_York")!)
        #expect(us.distanceUnit == .mi && us.weightUnit == .lb && us.swimUnit == .yd)
        #expect(us.weekStart == .sunday && us.timeZone == "America/New_York")
        var mondays = Calendar(identifier: .gregorian)
        mondays.firstWeekday = 2
        let uk = ProfileChanges.deviceDefaults(locale: Locale(identifier: "en_GB"), calendar: mondays, timeZone: TimeZone(identifier: "Europe/London")!)
        #expect(uk.distanceUnit == .km && uk.weightUnit == .kg && uk.swimUnit == .m && uk.weekStart == .monday)
    }
}

/// Changing answers in the setup flow after onboarding keeps what onboarding heard.
struct PlanDraftMemoryTests {
    private func state(primaryDate: String?, secondary: (String, String)) throws -> TrainingSetupState {
        let json = """
        {"saved": true, "goal_options": [{"sport": "running", "kind": "further", "label": "Run further"},
          {"sport": "running", "kind": "faster", "label": "Run faster"}, {"sport": "cycling", "kind": "faster", "label": "Ride stronger"}],
         "recorded_sessions_per_week": null, "has_swimming": false,
         "goals": [{"sport": "running", "role": "primary", "kind": "further", "target_date": \(primaryDate.map { "\"\($0)\"" } ?? "null")},
                   {"sport": "\(secondary.0)", "role": "secondary", "kind": "\(secondary.1)", "target_date": null}],
         "experience": "some", "recent_sessions_per_week": 3, "weekly_minutes": 300, "longest_session_minutes": null,
         "equipment": "full_gym", "days": [{"weekday": 1, "time_of_day": ""}]}
        """
        return try APIClient.decoder.decode(TrainingSetupState.self, from: Data(json.utf8))
    }

    @Test func theRaceDayStaysWithItsGoalAndGoesWithIt() throws {
        var draft = PlanDraft(from: try state(primaryDate: "2027-04-26", secondary: ("cycling", "faster")))
        #expect(draft.input?.goals.first?.targetDate == "2027-04-26")
        draft.weeklyMinutes = 240
        #expect(draft.input?.goals.first?.targetDate == "2027-04-26")
        draft.choose(goal: TrainingSetupState.GoalOption(sport: "running", kind: "faster", label: "Run faster"))
        #expect(draft.input?.goals.first?.targetDate == nil)
    }

    @Test func aSecondGoalKeepsWhetherItWasFasterOrFurther() throws {
        let draft = PlanDraft(from: try state(primaryDate: nil, secondary: ("cycling", "faster")))
        #expect(draft.input?.goals.last == SetupGoal(sport: "cycling", role: "secondary", kind: "faster"))
    }
}

private final class Token {}
