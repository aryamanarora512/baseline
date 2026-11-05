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
        /// "Tomorrow" or a weekday; nil when the session is today.
        var dayLabel: String?
        var sport: String
        var focus: String
        var minutes: Int?
        var title: String
        /// One short line, such as "Squat 190 × 7" or "Zone 2, 140–189 W".
        var target: String?
        var suggestsWorkout: Bool?
    }

    /// ready, no_schedule, or empty
    var status: String
    var session: Upcoming?
    var message: String?
}

struct SportOverview: Decodable, Sendable {
    var sport: String
    var sentences: [String]
    var basis: String
    var calculationVersion: String
}

/// Cycling power week by week: three series with smoothed curves, plus the FTP
/// estimate, the zone 2 target, and tips. `value` is a week's actual number; `trend`
/// is the curve drawn through it, and is nil where a curve doesn't reach.
struct PowerTrend: Decodable, Sendable {
    struct Week: Decodable, Identifiable, Sendable {
        struct RideRef: Decodable, Identifiable, Sendable {
            var activityId: Int
            var label: String
            var name: String
            var id: Int { activityId }
        }

        var start: String
        var period: String
        var inProgress: Bool
        var rides: [RideRef]
        var id: String { start }
    }

    struct Point: Decodable, Identifiable, Sendable {
        var start: String
        var value: Double?
        var display: String?
        var trend: Double?
        var minutes: Int?
        var id: String { start }
    }

    struct Series: Decodable, Identifiable, Sendable {
        /// zone2, zone3, or weighted
        var key: String
        var label: String
        var available: Bool
        var reason: String?
        var points: [Point]
        var latestDisplay: String?
        var latestWeek: String?
        var change: String?
        var changeWatts: Int?
        var id: String { key }
    }

    struct Ftp: Decodable, Sendable {
        struct Estimate: Decodable, Sendable {
            var value: Int
            var method: String
            var activityId: Int?
            var explanation: String
        }

        var estimate: Estimate?
        var comparison: String?
        var settingWatts: Int?
        var projection: String?
    }

    struct Zone2Target: Decodable, Sendable {
        var range: String
        var share: String
        var basis: String
    }

    struct Tip: Decodable, Identifiable, Sendable {
        var id: String
        var text: String
    }

    var range: String
    var rangeLabel: String
    var ranges: [RangeChoice]
    var weeks: [Week]
    var series: [Series]
    var prompt: String?
    var ftp: Ftp
    var zone2Target: Zone2Target?
    var tips: [Tip]
    var definition: String
    var calculationVersion: String
}
