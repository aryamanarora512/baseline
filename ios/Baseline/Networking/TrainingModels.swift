import Foundation

// Activities, imports, and progress as the API returns them. Every number the
// app shows comes pre-formatted from the server ("display" fields), so units and
// rounding are decided in one place.

struct ActivityDisplay: Decodable, Equatable, Sendable {
    var distance: String?
    var timer: String?
    var elapsed: String?
    var elevation: String?
    var activeSwim: String?
    var paceDistance: String?
    var pace: String?
    var pool: String?
    var environment: String
}

struct SourceDetail: Decodable, Equatable, Sendable {
    var label: String
    var fileName: String?
    var device: String?
    var importedAt: Date?
}

struct Activity: Decodable, Identifiable, Equatable, Sendable {
    var id: Int
    var sport: String
    var name: String
    var startedAt: Date
    var localDate: String
    var elapsedSeconds: Double?
    var timerSeconds: Double?
    var distanceM: Double?
    var elevationGainM: Double?
    var environment: String
    var isVirtual: Bool
    var poolLengthM: Double?
    var poolLengthUnit: String
    var activeSwimSeconds: Double?
    var paceDistanceM: Double?
    var qualityNotes: [String]
    var notes: String
    var source: String
    var sourceDetail: SourceDetail
    var multisportGroup: String?
    var display: ActivityDisplay
    var hasSamples: Bool?
    /// Sets by exercise; only weightlifting sessions have them.
    var strength: StrengthDetail?

    var isManual: Bool { source == "manual" }
    var sportView: SportView? { SportView(rawValue: sport) }
}

struct ActivityList: Decodable, Sendable {
    var count: Int
    var results: [Activity]
}

/// A ride, run, or swim typed in by the athlete, in their own units.
struct ManualActivityInput: Encodable, Sendable {
    var sport: String
    var name: String
    var startedAt: Date
    var distance: Double?
    var distanceUnit: String?
    var timerSeconds: Double?
    var elapsedSeconds: Double?
    var elevationGain: Double?
    var elevationUnit: String?
    var environment: String
    var poolLength: Double?
    var poolLengthUnit: String?
    var activeSwimSeconds: Double?
    var notes: String
}

struct ActivityMetadataChange: Encodable, Sendable {
    var name: String?
    var notes: String?
    var environment: String?
}

// MARK: - Import

struct PossibleDuplicate: Decodable, Equatable, Sendable {
    var id: Int
    var name: String
    var localDate: String
    var source: String
}

struct PreviewSession: Decodable, Equatable, Sendable {
    var index: Int
    var sport: String
    var name: String
    var localDate: String
    var localTime: String
    var display: ActivityDisplay
    var qualityNotes: [String]
    var possibleDuplicates: [PossibleDuplicate]
}

struct AlreadyImported: Decodable, Equatable, Sendable {
    var importedAt: Date
    var activityIds: [Int]
}

struct ImportPreview: Decodable, Equatable, Sendable {
    var fileName: String
    var device: String
    var sessions: [PreviewSession]
    var skipped: [String]
    var multisport: Bool
    var alreadyImported: AlreadyImported?
}

struct ImportResult: Decodable, Sendable {
    var activities: [Activity]
    var skipped: [String]
}

// MARK: - Progress

struct MetricInfo: Decodable, Equatable, Sendable {
    var key: String
    var label: String
    var kind: String
    var unit: String
    var definition: String
}

struct MetricOption: Decodable, Equatable, Identifiable, Sendable {
    var key: String
    var label: String
    var available: Bool
    var reason: String?
    var id: String { key }
}

struct WeekSegment: Decodable, Equatable, Sendable {
    var key: String
    var label: String
    var value: Double?
    var display: String
}

struct ProgressWeek: Decodable, Equatable, Identifiable, Sendable {
    var start: String
    var end: String
    var label: String
    var period: String
    var inProgress: Bool
    var status: String
    var value: Double?
    var display: String
    var activityCount: Int
    var includedCount: Int
    var notes: [String]
    var segments: [WeekSegment]
    var rollingMean: Double?
    var rollingMeanDisplay: String?
    var id: String { start }
}

struct Headline: Decodable, Equatable, Sendable {
    struct Current: Decodable, Equatable, Sendable {
        var label: String
        var display: String
    }
    var label: String
    var display: String
    var period: String
    var change: String?
    var current: Current?
}

struct PoolContext: Decodable, Equatable, Identifiable, Sendable {
    var key: String
    var label: String
    var sessions: Int
    var id: String { key }
}

struct ProgressFilters: Decodable, Equatable, Sendable {
    var includeIndoor: Bool?
    var indoorCount: Int?
    var indoorLabel: String?
}

struct DisciplineSummary: Decodable, Equatable, Identifiable, Sendable {
    var key: String
    var label: String
    var display: String
    var sessions: Int
    var missingDistance: Int
    var id: String { key }
}

struct ProgressSeries: Decodable, Equatable, Sendable {
    var sport: String
    var metric: MetricInfo
    var metrics: [MetricOption]
    var timeZone: String
    var weekStartsOn: String
    var hasActivities: Bool
    var weeks: [ProgressWeek]
    var rollingMeanLabel: String?
    var headline: Headline
    var observation: String?
    var contexts: [PoolContext]
    var context: String?
    var filters: ProgressFilters
    var summaries: [DisciplineSummary]
    var disclosures: [String]
    var calculationVersion: String
}

struct WeekActivity: Decodable, Equatable, Identifiable, Sendable {
    var id: Int
    var name: String
    var sport: String
    var localDate: String
    var included: Bool
    var contribution: String?
    var reason: String?
}

struct WeekDetail: Decodable, Equatable, Sendable {
    struct Segment: Decodable, Equatable, Sendable {
        var key: String
        var label: String
        var display: String
    }
    var period: String
    var inProgress: Bool
    var metric: MetricInfo.Short
    var display: String
    var segments: [Segment]
    var activities: [WeekActivity]
    var summaries: [DisciplineSummary]
}

extension MetricInfo {
    struct Short: Decodable, Equatable, Sendable {
        var key: String
        var label: String
        var definition: String
    }
}

/// What the Progress panel asks the server for.
struct ProgressQuery: Hashable, Sendable {
    var sport: String
    var metric: String
    var range: String
    var context: String?
    var includeIndoor: Bool = true

    var items: [String: String] {
        var query = ["sport": sport, "range": range, "include_indoor": includeIndoor ? "true" : "false"]
        if !metric.isEmpty { query["metric"] = metric }  // empty: the sport's default metric
        if let context { query["context"] = context }
        return query
    }
}
