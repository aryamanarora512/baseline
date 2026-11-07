import Foundation

// The coach as the API returns it. Understanding and scheduling happen on the server;
// the app sends words and shows what comes back.

struct CoachMessage: Encodable, Sendable {
    var text: String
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
        /// moved, shortened, eased, or dropped.
        var kind: String
        var title: String
        var detail: String
        var id: Int { sessionId }

        var tag: String {
            switch kind {
            case "moved": "Moved"
            case "shortened": "Shorter"
            case "eased": "Easier"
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
