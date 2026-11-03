import Foundation

// The weekly schedule, the next session, the per-sport overview, and the
// cycling power trend, as the API returns them.

struct WeeklySchedule: Codable, Sendable {
    struct Planned: Codable, Hashable, Identifiable, Sendable {
        var sport: String
        var focus: String
        var minutes: Int?
        var timeOfDay: String
        /// Present in responses only.
        var focusLabel: String?
        var title: String?
        var id = UUID()

        enum CodingKeys: String, CodingKey { case sport, focus, minutes, timeOfDay, focusLabel, title }
    }

    struct Day: Codable, Identifiable, Sendable {
        var weekday: Int
        var name: String?
        var sessions: [Planned]
        var id: Int { weekday }
    }

    struct Choice: Codable, Hashable, Sendable {
        var key: String
        var label: String
    }

    var days: [Day]
    var focuses: [Choice]?
    var sports: [String]?
}

/// The body sent to replace the week.
struct WeeklyScheduleInput: Encodable, Sendable {
    struct Day: Encodable, Sendable {
        var weekday: Int
        var sessions: [Session]
    }

    struct Session: Encodable, Sendable {
        var sport: String
        var focus: String
        var minutes: Int?
        var timeOfDay: String
    }

    var days: [Day]
}

struct NextSessionState: Decodable, Sendable {
    struct Upcoming: Decodable, Sendable {
        var date: String
        var when: String
        var weekday: String
        var timeOfDay: String
        var sport: String
        var focus: String
        var focusLabel: String
        var minutes: Int?
        var title: String
        var advice: String?
        var suggestsWorkout: Bool?
    }

    /// ready, no_schedule, or empty
    var status: String
    var session: Upcoming?
    var after: [Upcoming]?
    var message: String?
}

struct SportOverview: Decodable, Sendable {
    var sport: String
    var sentences: [String]
    var basis: String
    var calculationVersion: String
}

struct PowerTrend: Decodable, Sendable {
    struct Point: Decodable, Identifiable, Sendable {
        var activityId: Int
        var date: String
        var label: String
        var name: String
        var value: Double
        var display: String
        var minutes: Int?
        var id: Int { activityId }
    }

    struct Step: Decodable, Sendable {
        var date: String
        var value: Int
    }

    struct Projection: Decodable, Sendable {
        var available: Bool
        var text: String
        var watts: Int?
        var byLabel: String?
        var gain: Int?
    }

    var range: String
    var rangeLabel: String
    var ranges: [RangeChoice]
    var points: [Point]
    var ftpHistory: [Step]
    var ftpText: String
    var projection: Projection
    var definition: String
}
