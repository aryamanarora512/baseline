import Foundation

// The coach as the API returns it. Understanding and scheduling happen on the server;
// the app sends words and shows what comes back.

struct CoachMessage: Encodable, Sendable {
    var text: String
    /// What the athlete tapped to open the coach, such as an insight on Today.
    var context: String?
    /// The conversation so far, oldest first, so a reply can follow on from it. The server
    /// reads it for this one reply and never stores it.
    var history: [ConversationTurn] = []
}

/// One side of an exchange with the coach, as the server reads conversation history.
struct ConversationTurn: Codable, Hashable, Sendable {
    enum Role: String, Codable, Sendable { case athlete, coach }
    var role: Role
    var text: String

    /// The most the server reads; older turns are left off.
    static let limit = 10
}

struct CoachMove: Encodable, Sendable {
    var sessionId: Int
    var date: String
}

struct CoachEmptyBody: Encodable, Sendable {}

struct CoachStatus: Decodable, Sendable {
    var provider: String
    var modelAvailable: Bool
    var hasPlan: Bool
    var suggestions: [String]
}

struct CoachReply: Decodable, Sendable {
    var reply: String
    var proposal: CoachProposal?
    var suggestions: [String]
    /// build_plan or change_goals, when the next step is the setup flow.
    var action: String?
    var source: String
    /// Nil when no model was involved; false when one was expected and couldn't be reached.
    var modelAvailable: Bool?
    var safety: Bool
    /// The papers behind an answer from Baseline's knowledge library.
    var sources: [CoachSource]?
    /// A new plan from one sentence, to review before anything is saved.
    var draft: CoachPlanDraft?
    /// How they're doing, or what they did: the block, weekly time by sport, and each goal's trend.
    var report: CoachReport?
    /// One session to look at: a workout designed for them, or a planned session explained.
    var workout: PlanSession?
    /// A short routine, such as 15 minutes of recovery.
    var routine: CoachRoutine?
    /// What kind of reply this is, such as readiness or progress.
    var topic: String?
}

/// "How am I doing?" as numbers to draw. Everything in it comes from recorded training.
struct CoachReport: Decodable, Sendable {
    struct Block: Decodable, Sendable {
        struct Week: Decodable, Identifiable, Sendable {
            var number: Int
            var done: Int
            var planned: Int
            var current: Bool
            var recovery: Bool
            var id: Int { number }
        }

        var week: Int
        var of: Int
        var weeks: [Week]
    }

    struct Volume: Decodable, Sendable {
        struct Entry: Decodable, Identifiable, Sendable {
            var week: String
            var label: String
            var sport: String
            var minutes: Int
            var id: String { week + sport }
        }

        var entries: [Entry]
        var sports: [String]
        var averageLabel: String?
        /// Lifts recorded without a time count as sessions, not minutes.
        var untimedSessions: Int
    }

    struct Goal: Decodable, Identifiable, Sendable {
        struct Point: Decodable, Sendable {
            var week: String
            var value: Double
            var display: String?
        }

        var label: String
        var sport: String
        var measure: String
        var value: String?
        var change: String?
        var verdict: String
        var verdictLabel: String
        var lowerIsBetter: Bool
        var points: [Point]
        var id: String { label }
    }

    var block: Block?
    var volume: Volume
    var goals: [Goal]
}

struct CoachRoutine: Decodable, Sendable {
    struct Step: Decodable, Identifiable, Sendable {
        var label: String
        var minutes: Int
        var detail: String
        var id: String { label }
    }

    var title: String
    var minutes: Int
    var steps: [Step]
    var note: String
}

/// One paper an answer rests on. The answer's words are the library's, written from its abstract.
/// Where an answer came from: a paper behind a library entry, or a page of one of the
/// coach's own documents (decision 063), which has no link and hasn't been reviewed.
struct CoachSource: Decodable, Identifiable, Sendable {
    var kind: String? = "paper"
    var concept: String
    var title: String
    var journal: String
    var year: Int?
    var design: String
    var url: String
    var page: Int?
    /// False until a person has signed off the library entry.
    var reviewed: Bool
    var isDocument: Bool { kind == "document" }
    var id: String { isDocument ? "\(title)#\(page ?? 0)" : url }
}

/// A week the coach built from what the athlete asked for. Starting it saves `input`, the
/// same way the setup flow does, and the server builds the plan again from scratch.
struct CoachPlanDraft: Decodable, Identifiable, Sendable {
    struct Reason: Decodable, Identifiable, Sendable {
        var title: String
        var reason: String
        /// "studied" or "convention".
        var evidence: String
        var concept: String
        var id: String { title }
    }

    var input: TrainingSetupInput
    var proposal: PlanProposal
    var reasons: [Reason]
    var tradeoffs: [String]
    var id: String { input.goals.map { "\($0.sport)-\($0.role)" }.joined(separator: ",") + "-\(input.weeklyMinutes)" }
}

/// A change waiting for approval: the week before, the week after, and what differs.
struct CoachProposal: Decodable, Identifiable, Sendable {
    struct Day: Decodable, Identifiable, Sendable {
        var date: String
        var letter: String
        var number: Int
        var isToday: Bool
        var blocked: Bool
        var id: String { date }
    }

    struct BoardSession: Decodable, Identifiable, Hashable, Sendable {
        var id: Int
        var date: String
        var sport: String
        var title: String
        var minutes: Int
        var duration: String
        var intensity: String
        var state: String
    }

    struct Line: Decodable, Identifiable, Sendable {
        var sessionId: Int
        /// moved, shortened, eased, swapped, or dropped.
        var kind: String
        var title: String
        var detail: String
        var id: Int { sessionId }

        var tag: String {
            switch kind {
            case "moved": "Moved"
            case "shortened": "Shorter"
            case "eased": "Easier"
            case "swapped": "Swapped"
            default: "Dropped"
            }
        }
    }

    var id: Int
    var status: String
    var explanation: String
    var request: String
    var source: String
    var days: [Day]
    var before: [BoardSession]
    var after: [BoardSession]
    var changes: [Line]
    var unchanged: Int
    var beforeLabel: String
    var afterLabel: String
}
