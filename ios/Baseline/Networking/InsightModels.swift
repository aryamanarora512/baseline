import Foundation

// The training page's visual analytics as the API returns them. Every number is
// calculated on the server (training/calendar.py, power_curve.py, running.py,
// triathlon.py, blocks.py); the app only lays it out.

struct RangeChoice: Decodable, Identifiable, Hashable, Sendable {
    var key: String
    var label: String
    var id: String { key }
}

// MARK: - Training calendar

/// The last 8 weeks, one square per day, coloured by the day's effort points.
struct TrainingCalendar: Decodable, Sendable {
    /// One session's effort: how it was measured and how hard it was.
    struct Session: Decodable, Identifiable, Sendable {
        var activityId: Int
        var sport: String
        var name: String
        var minutes: Int?
        /// After the sport weight; nil when the session can't be scored.
        var points: Int?
        var basePoints: Int?
        var weight: Double
        /// power, heart rate, assumed, sets, or none
        var basis: String
        var intensity: String
        var intensityLabel: String
        var intensityRank: Int?
        var detail: String
        var id: Int { activityId }
    }

    struct Day: Decodable, Identifiable, Sendable {
        var date: String
        var label: String
        var sessions: Int
        var points: Int
        var minutes: Int
        /// 0 (nothing) to 1 (full colour), from the day's points.
        var shade: Double
        var level: Int
        var items: [Session]
        var id: String { date }
    }

    struct Summary: Decodable, Sendable {
        struct HardestDay: Decodable, Sendable {
            var date: String
            var label: String
            var points: Int
        }

        struct SportShare: Decodable, Identifiable, Sendable {
            var sport: String
            var label: String
            var points: Int
            var share: Double
            var id: String { sport }
        }

        var sessions: Int
        var activeDays: Int
        var points: Int
        var hours: Int
        var lastWeekHours: Double
        var lastWeekLabel: String
        var thisWeekPoints: Int
        var usualWeekPoints: Int?
        var currentStreakWeeks: Int
        var longestStreakWeeks: Int
        var hardestDay: HardestDay?
        var bySport: [SportShare]
        var assumedSessions: Int
    }

    var firstDay: String
    var today: String
    var weekStart: String
    var windowWeeks: Int
    var days: [Day]
    var summary: Summary
    var definition: String
    var calculationVersion: String
}

// MARK: - Cycling power curve

struct PowerCurve: Decodable, Sendable {
    struct Effort: Decodable, Sendable {
        var watts: Int
        var activityId: Int
        var date: String
        var label: String
        var name: String
    }

    struct Point: Decodable, Identifiable, Sendable {
        var seconds: Int
        var label: String
        var current: Effort?
        var comparison: Effort?
        var id: Int { seconds }
    }

    struct Tile: Decodable, Identifiable, Sendable {
        var seconds: Int
        var label: String
        var phrase: String
        var current: Effort?
        var comparison: Effort?
        /// up, down, same, new, or none
        var status: String
        var changePercent: Double?
        var id: Int { seconds }
    }

    var range: String
    var rangeLabel: String
    var ranges: [RangeChoice]
    var compare: String
    var comparisonLabel: String
    var ridesInPeriod: Int
    var points: [Point]
    var fingerprint: [Tile]
    var sentence: String?
    var definition: String
    var calculationVersion: String
}

// MARK: - Running explorer

struct RunningExplorer: Decodable, Sendable {
    struct Point: Decodable, Identifiable, Sendable {
        var activityId: Int
        var date: String
        var label: String
        var name: String
        /// Seconds per km or mile.
        var pace: Double
        var paceDisplay: String
        var elapsedPaceDisplay: String?
        var heartRate: Int
        var distanceDisplay: String
        /// 0 for the oldest run in range, 1 for the newest.
        var recency: Double
        var id: Int { activityId }
    }

    struct Comparison: Decodable, Sendable {
        var band: String
        var sentence: String
        var changeSeconds: Double?
        var before: String?
        var after: String?
    }

    var range: String
    var rangeLabel: String
    var ranges: [RangeChoice]
    var unit: String
    var points: [Point]
    var comparison: Comparison?
    var leftOut: Int
    var leftOutReason: String?
    var definition: String
}

// MARK: - Triathlon balance

struct TriathlonBalance: Decodable, Sendable {
    struct Week: Decodable, Identifiable, Sendable {
        var start: String
        var label: String
        var inProgress: Bool
        var minutes: [String: Int]
        var id: String { start }
    }

    struct Share: Decodable, Identifiable, Sendable {
        var sport: String
        var label: String
        var minutes: Int
        var hoursDisplay: String
        var share: Double
        var id: String { sport }
    }

    struct Brick: Decodable, Identifiable, Sendable {
        struct Leg: Decodable, Sendable {
            var weightedPower: Int?
            var heartRate: Int?
            var duration: String?
            var pace: String?
        }

        var date: String
        var label: String
        var rideActivityId: Int
        var runActivityId: Int
        var bike: Leg
        var transition: String
        var run: Leg
        var id: Int { rideActivityId }
    }

    var range: String
    var ranges: [RangeChoice]
    var weeks: [Week]
    var shares: [Share]
    var bricks: [Brick]
    var definition: String
}

// MARK: - Block time machine

struct BlockComparison: Decodable, Sendable {
    struct Block: Decodable, Sendable {
        struct Listed: Decodable, Identifiable, Sendable {
            var activityId: Int
            var date: String
            var label: String
            var sport: String
            var name: String
            var id: Int { activityId }
        }

        var start: String
        var end: String
        var label: String
        var sessions: Int
        var activities: [Listed]
    }

    struct Row: Decodable, Identifiable, Sendable {
        var label: String
        var a: String
        var b: String
        var changePercent: Double?
        var id: String { label }
    }

    struct SportRows: Decodable, Identifiable, Sendable {
        var sport: String
        var label: String
        var rows: [Row]
        var id: String { sport }
    }

    struct Effort: Decodable, Identifiable, Sendable {
        var label: String
        var a: String?
        var aActivityId: Int?
        var b: String?
        var bActivityId: Int?
        var changePercent: Double?
        var id: String { label }
    }

    var a: Block
    var b: Block
    var perWeek: Bool
    var sports: [SportRows]
    var bestEfforts: [Effort]
    var note: String?
}

// MARK: - Weightlifting records

struct RepRecord: Decodable, Identifiable, Sendable {
    var reps: Int
    var label: String
    var weight: String?
    var date: String?
    var activityId: Int?
    var set: String?
    var id: Int { reps }
}

struct RecordEvent: Decodable, Identifiable, Sendable {
    var date: String
    var label: String
    var activityId: Int
    var exercise: String
    var exerciseKey: String
    var record: String
    var detail: String
    var id: String { "\(activityId)-\(exerciseKey)-\(record)" }
}
