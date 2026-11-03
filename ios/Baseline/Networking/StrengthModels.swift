import Foundation

// Weightlifting as the API returns it. Weights travel in the athlete's weight
// unit; the server stores kilograms and formats every "display" string.

/// One exercise in the catalog, with what its logged weight means.
struct ExerciseInfo: Decodable, Hashable, Identifiable, Sendable {
    var key: String
    var name: String
    var primary: [String]
    var secondary: [String]
    var equipment: String
    /// The logged weight is load added to the body; 0 means body weight alone.
    var bodyweight: Bool
    var howToLog: String

    var id: String { key }
    var muscles: String { (primary + secondary).joined(separator: ", ") }
}

struct ExerciseCatalog: Decodable, Sendable {
    var libraryVersion: String
    var weightUnit: WeightUnit
    var exercises: [CatalogEntry]
}

/// A catalog exercise plus the athlete's most recent session of it, used to prefill the dial.
struct CatalogEntry: Decodable, Identifiable, Sendable {
    struct LastSession: Decodable, Sendable {
        var date: String
        var label: String
        var sets: [LastSet]
    }

    struct LastSet: Decodable, Sendable {
        var weight: Double
        var reps: Int
        var display: String
    }

    var info: ExerciseInfo
    var last: LastSession?
    var id: String { info.key }

    private enum CodingKeys: String, CodingKey { case last }

    init(from decoder: Decoder) throws {
        info = try ExerciseInfo(from: decoder)
        last = try decoder.container(keyedBy: CodingKeys.self).decodeIfPresent(LastSession.self, forKey: .last)
    }
}

struct StrengthSetInput: Encodable, Equatable, Sendable {
    var exercise: String
    var weight: Double
    var reps: Int
}

struct StrengthSessionInput: Encodable, Sendable {
    var startedAt: Date
    var name: String
    var notes: String
    var weightUnit: WeightUnit
    var sets: [StrengthSetInput]
}

/// A logged session's sets, grouped by exercise in the order they were done.
struct StrengthDetail: Decodable, Equatable, Sendable {
    struct Group: Decodable, Equatable, Sendable {
        var key: String
        var name: String
        var sets: [LoggedSet]
    }

    struct LoggedSet: Decodable, Equatable, Sendable {
        var weightKg: Double
        var reps: Int
        var display: String
    }

    var exercises: [Group]
    var setCount: Int
    var summary: String
    var weightUnit: WeightUnit
}

// MARK: - Progress

struct StrengthOverview: Decodable, Sendable {
    var exercises: [ExerciseSummary]
    var recentRecords: [RecordEvent]
    var weightUnit: WeightUnit
    var calculationVersion: String
}

struct ExerciseSummary: Decodable, Identifiable, Sendable {
    struct MetricRef: Decodable, Sendable {
        var key: String
        var label: String
    }

    var exercise: ExerciseInfo
    var metric: MetricRef
    var latest: String?
    var latestDate: String?
    var lastSession: String
    var lastSets: [String]
    var sessions: Int
    var sparkline: [Double]
    var id: String { exercise.key }
}

struct ExerciseProgress: Decodable, Sendable {
    struct Metric: Decodable, Sendable {
        var key: String
        var label: String
        /// weight, volume, or reps
        var kind: String
        var definition: String
        var unit: String
    }

    struct Headline: Decodable, Sendable {
        var label: String
        var display: String
        var date: String
        var change: String?
        var best: String?
    }

    struct RangeOption: Decodable, Identifiable, Sendable {
        var key: String
        var label: String
        var id: String { key }
    }

    var exercise: ExerciseInfo
    var metric: Metric
    var metrics: [MetricOption]
    var range: String
    var rangeLabel: String
    var ranges: [RangeOption]
    var hasSessions: Bool
    var headline: Headline?
    var points: [ExercisePoint]
    var history: [ExercisePoint]
    /// Heaviest recorded lift for at least N reps; nil for bodyweight exercises.
    var repRecords: [RepRecord]?
    var records: [RecordEvent]
    var disclosures: [String]
    var calculationVersion: String
    var libraryVersion: String
}

/// One session of one exercise. `value` is nil (never 0) when the metric can't be computed.
struct ExercisePoint: Decodable, Identifiable, Sendable {
    var activityId: Int
    var date: String
    var label: String
    var name: String
    var value: Double?
    var display: String?
    var missingReason: String?
    var sets: [String]
    var id: Int { activityId }

    /// Noon on the session's local date, so the chart's date axis never shifts a day.
    var day: Date? { DateText.day(date) }
}
