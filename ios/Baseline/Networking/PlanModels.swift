import Foundation

// Goals, availability, the training plan, and Today, as the API returns them.
// The planner runs on the server; the app only displays and edits its inputs.

struct TrainingSetupInput: Codable, Sendable {
    var goals: [SetupGoal]
    var experience: String
    /// Nil means "not sure": the server reads recorded training or assumes, and says so.
    var recentSessionsPerWeek: Int?
    var weeklyMinutes: Int
    var longestSessionMinutes: Int?
    var equipment: String
    var days: [SetupDay]
}

struct SetupGoal: Codable, Hashable, Sendable {
    var sport: String
    var role: String
    var kind: String
    /// A race day, as "2027-06-14", on the main goal. Plans don't build toward it yet.
    var targetDate: String? = nil
}

struct SetupDay: Codable, Hashable, Sendable {
    var weekday: Int
    var timeOfDay: String
}

struct TrainingSetupState: Decodable, Sendable {
    struct GoalOption: Decodable, Identifiable, Hashable, Sendable {
        var sport: String
        var kind: String
        var label: String
        var id: String { "\(sport)-\(kind)" }
    }

    var saved: Bool
    var goalOptions: [GoalOption]
    var recordedSessionsPerWeek: Int?
    var hasSwimming: Bool
    var goals: [SetupGoal]
    var experience: String
    var recentSessionsPerWeek: Int?
    var weeklyMinutes: Int
    var longestSessionMinutes: Int?
    var equipment: String
    var days: [SetupDay]
}

/// One block of a run or ride: `effort` is how it should feel, 1 (very easy) to 5.
struct PlanSegment: Decodable, Hashable, Sendable {
    var label: String
    var minutes: Int
    var effort: Int
    var cue: String
    /// Watts, when the session is a ride and an FTP is set.
    var target: String?

    struct Block: Sendable {
        var segment: PlanSegment
        var count: Int
    }

    /// The three words under a workout's shape, such as "Warm-up, Work / Recovery, Cool-down".
    static func legend(_ segments: [PlanSegment]) -> [String] {
        guard let first = segments.first, let last = segments.last, segments.count > 1 else { return segments.map(\.label) }
        let middle = segments.dropFirst().dropLast()
        let isRepeating = Set(middle.map(\.label)).count > 1
        let main = isRepeating ? "Work / Recovery" : middle.first?.label
        return [first.label, main, last.label].compactMap { $0 }
    }

    /// Repeats ("Quick", "Recover", "Quick", …) as one line each, in first-seen order.
    static func grouped(_ segments: [PlanSegment]) -> [Block] {
        var blocks: [Block] = []
        for segment in segments {
            if let index = blocks.firstIndex(where: { $0.segment == segment }) {
                blocks[index].count += 1
            } else {
                blocks.append(Block(segment: segment, count: 1))
            }
        }
        return blocks
    }
}

struct PlanExercise: Decodable, Hashable, Identifiable, Sendable {
    var key: String
    var name: String
    var sets: Int
    var reps: String
    /// From logged sets, e.g. "Squat 190 × 7". Nil until the exercise has been logged.
    var target: String?
    var basedOn: String?
    var id: String { key }
}

/// A session in a plan. Sessions in a proposal aren't saved yet, so they have no id, date, or state.
struct PlanSession: Decodable, Hashable, Sendable {
    var id: Int?
    var date: String?
    var weekday: Int?
    var dayLabel: String?
    var recoveryWeek: Bool?
    /// upcoming, today, completed, skipped, or missed.
    var state: String?
    var markedDone: Bool?
    var activityId: Int?
    var sport: String
    var title: String
    var templateKey: String
    var intensity: String
    var minutes: Int
    var duration: String
    var purpose: String
    var timeOfDay: String
    var segments: [PlanSegment]
    var exercises: [PlanExercise]
    var cue: String?
    var headline: String?
    /// Set when an approved change touched it, such as "Moved from Friday".
    var changeNote: String?

    var isDone: Bool { state == "completed" }
    var isOpen: Bool { state == "today" || state == "upcoming" || state == "missed" }
}

struct PlanProposal: Decodable, Sendable {
    struct Day: Decodable, Identifiable, Sendable {
        var weekday: Int
        var name: String
        var session: PlanSession
        var id: Int { weekday }
    }

    var status: String
    var message: String?
    var days: [Day]
    var plannedLabel: String?
    var budgetLabel: String?
    var weeks: Int?
    var assumptions: [String]
    var notes: [String]
}

struct PlanWeekState: Decodable, Sendable {
    struct LastChange: Decodable, Sendable {
        var id: Int
        var explanation: String
    }

    struct Plan: Decodable, Sendable {
        var id: Int
        var startDate: String
        var endDate: String
        var budgetLabel: String
        var assumptions: [String]
        var notes: [String]
    }

    struct Day: Decodable, Identifiable, Sendable {
        var date: String
        var weekday: Int
        var name: String
        var isToday: Bool
        var blocked: Bool
        var limitMinutes: Int?
        var sessions: [PlanSession]
        var id: String { date }

        var dayNumber: String { String(date.suffix(2).drop { $0 == "0" }) }
    }

    struct Week: Decodable, Sendable {
        var start: String
        var title: String
        var plannedMinutes: Int
        var plannedLabel: String
        var freeLabel: String?
        var previous: String?
        var next: String?
        var recoveryWeek: Bool
        var days: [Day]
    }

    var status: String
    var plan: Plan?
    var week: Week?
    var lastChange: LastChange?
}

/// One week of a block, drawn as a moon that fills as sessions get done.
struct BlockWeek: Decodable, Identifiable, Sendable {
    var number: Int
    var done: Int
    var planned: Int
    var phase: Double
    var current: Bool
    var recovery: Bool
    var id: Int { number }
}

struct TrainingBlock: Decodable, Sendable {
    var week: Int
    var of: Int
    var weeks: [BlockWeek]
    var done: Int
    var planned: Int
}

/// One day on the training path: what was planned, and what really happened. Height is
/// that day's planned work, from 0 (a rest day, on the line) to 1. It isn't a fitness score.
struct PathDay: Decodable, Identifiable, Hashable, Sendable {
    var date: String
    var dateLabel: String
    var letter: String
    var number: Int
    var week: Int
    var isToday: Bool
    /// completed, today, upcoming, missed, skipped, rest, or before_plan.
    var state: String
    var statusLabel: String
    var planned: Bool
    var sport: String?
    var title: String?
    var duration: String?
    var recovery: Bool
    var height: Double
    var session: PlanSession?
    var activityId: Int?
    var id: String { date }
}

struct TodayState: Decodable, Sendable {
    struct WeekCount: Decodable, Sendable {
        var done: Int
        var planned: Int
        var phase: Double
        var leftLabel: String?
    }

    struct PrimaryGoal: Decodable, Sendable {
        var label: String
        var sport: String
    }

    /// One short line about the athlete's own goals. Tapping it opens the coach with it as context.
    struct Insight: Decodable, Equatable, Sendable {
        var text: String
        var goalLabel: String
        var sport: String
        var suggestions: [String]
    }

    var date: String
    var dateLabel: String
    /// ready, no_plan, or finished.
    var status: String
    /// day while there's training left today; night once it's done, or on a rest day.
    var mode: String
    var sessions: [PlanSession]
    var upcoming: [PlanSession]
    var week: WeekCount?
    var block: TrainingBlock?
    var path: [PathDay]
    var primaryGoal: PrimaryGoal?
    var insight: Insight?

    /// Today's session while it's still to do.
    var openToday: PlanSession? { sessions.first { $0.state == "today" } }
    /// Today's session once it's been done or skipped.
    var finishedToday: PlanSession? { sessions.first { $0.state != "today" } }
}

/// Am I moving toward my goals? One measure per goal, from recorded training.
struct GoalProgressState: Decodable, Sendable {
    struct Point: Decodable, Identifiable, Sendable {
        var week: String
        var value: Double?
        var trend: Double?
        var display: String?
        var id: String { week }
        var day: Date? { DateText.day(week) }
    }

    struct Goal: Decodable, Identifiable, Sendable {
        var sport: String
        var role: String
        var goalLabel: String
        var roleLabel: String
        var title: String
        var value: String?
        var caption: String
        var change: String?
        var verdict: String
        var verdictLabel: String
        var lowerIsBetter: Bool
        var points: [Point]
        var definition: String
        var evidence: String?
        var id: String { sport }
    }

    var status: String
    var goals: [Goal]
    var block: TrainingBlock?
}

/// The answers while someone builds a plan. Kept apart from the screens so its rules can be tested.
struct PlanDraft: Equatable, Sendable {
    enum Question: Hashable, Sendable {
        case sports, goal, others, experience, time, equipment, review
    }

    static let order = ["running", "cycling", "strength"]

    var sports: Set<String> = []
    var mainGoal: TrainingSetupState.GoalOption?
    /// The one other sport to improve; any others are maintained.
    var improving: String?
    var experience = "some"
    var recent: Int?
    var days: Set<Int> = []
    var timeOfDay = ""
    var weeklyMinutes = 240
    var longest: Int?
    var equipment = "full_gym"
    /// Kept from the saved setup so changing other answers doesn't lose them: the race day on
    /// the main goal, and whether the second goal is faster or further.
    var mainTargetDate: String?
    var savedSecondary: SetupGoal?

    init() {}

    init(from state: TrainingSetupState) {
        sports = Set(state.goals.map(\.sport))
        if let main = state.goals.first(where: { $0.role == "primary" }) {
            mainGoal = state.goalOptions.first { $0.sport == main.sport && $0.kind == main.kind }
        }
        improving = state.goals.first { $0.role == "secondary" }?.sport
        mainTargetDate = state.goals.first { $0.role == "primary" }?.targetDate
        savedSecondary = state.goals.first { $0.role == "secondary" }
        experience = state.experience
        recent = state.recentSessionsPerWeek
        days = Set(state.days.map(\.weekday))
        timeOfDay = state.days.first?.timeOfDay ?? ""
        weeklyMinutes = state.weeklyMinutes
        longest = state.longestSessionMinutes
        equipment = state.equipment
    }

    var chosenSports: [String] { Self.order.filter(sports.contains) }

    var otherSports: [String] { chosenSports.filter { $0 != mainGoal?.sport } }

    /// Only the questions that apply: no lifting question without lifting, and so on.
    var questions: [Question] {
        var list: [Question] = [.sports, .goal]
        if sports.count > 1 { list.append(.others) }
        list += [.experience, .time]
        if sports.contains("strength") { list.append(.equipment) }
        list.append(.review)
        return list
    }

    func canContinue(from question: Question) -> Bool {
        switch question {
        case .sports: !sports.isEmpty
        case .goal: mainGoal != nil
        case .time: !days.isEmpty
        case .others, .experience, .equipment, .review: true
        }
    }

    mutating func toggle(sport: String) {
        if sports.contains(sport) { sports.remove(sport) } else { sports.insert(sport) }
        if let main = mainGoal, !sports.contains(main.sport) { mainGoal = nil }
        if let other = improving, !otherSports.contains(other) { improving = nil }
    }

    mutating func choose(goal: TrainingSetupState.GoalOption) {
        if goal != mainGoal { mainTargetDate = nil }  // the race day belonged to the old goal
        mainGoal = goal
        if improving == goal.sport { improving = nil }
    }

    var input: TrainingSetupInput? {
        guard let main = mainGoal else { return nil }
        var goals = [SetupGoal(sport: main.sport, role: "primary", kind: main.kind, targetDate: mainTargetDate)]
        for sport in otherSports {
            goals.append(sport == improving
                ? SetupGoal(sport: sport, role: "secondary", kind: sport == "strength" ? "stronger" : (savedSecondary?.sport == sport ? savedSecondary!.kind : "further"))
                : SetupGoal(sport: sport, role: "maintain", kind: ""))
        }
        return TrainingSetupInput(
            goals: goals, experience: experience, recentSessionsPerWeek: recent, weeklyMinutes: weeklyMinutes,
            longestSessionMinutes: longest, equipment: sports.contains("strength") ? equipment : "full_gym",
            days: days.sorted().map { SetupDay(weekday: $0, timeOfDay: timeOfDay) })
    }
}
