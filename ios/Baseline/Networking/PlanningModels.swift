import Foundation

// Ride analysis, training zones, and the next-workout recommendation, as the API
// returns them. Every number arrives formatted ("display"), so units and
// rounding are decided in one place on the server.

struct AnalysisMetric: Decodable, Identifiable, Equatable, Sendable {
    var key: String
    var label: String
    var display: String
    var definition: String
    var id: String { key }
}

struct ZoneRow: Decodable, Identifiable, Equatable, Sendable {
    var zone: Int
    var label: String
    var range: String
    var seconds: Double
    var share: Double
    var display: String
    var id: Int { zone }
}

struct PeakPower: Decodable, Equatable, Sendable {
    var label: String
    var display: String
}

struct Decoupling: Decodable, Equatable, Sendable {
    var available: Bool
    var reason: String?
    var display: String?
    var explanation: String?
}

struct RideClassification: Decodable, Equatable, Sendable {
    var category: String
    var label: String
    var basis: String
    var detail: String
}

struct ChartSeries: Decodable, Equatable, Sendable {
    var t: [Double]
    var segment: [Int]
    var power: [Double?]?
    var heartRate: [Double?]?
    var cadence: [Double?]?
    var bucketS: Int?
}

struct FtpValue: Decodable, Equatable, Identifiable, Sendable {
    var id: Int
    var watts: Int
    var effectiveDate: String
    var source: String
    var sourceLabel: String
    var note: String
}

struct RideAnalysis: Decodable, Equatable, Sendable {
    var available: Bool
    var reason: String?
    var ftp: FtpValue?
    var thresholdHr: Int?
    var recorded: String?
    var metrics: [AnalysisMetric]?
    var peaks: [PeakPower]?
    var powerZones: [ZoneRow]?
    var hrZones: [ZoneRow]?
    var decoupling: Decoupling?
    var classification: RideClassification?
    var series: ChartSeries?
    var limits: [String]?
    var calculationVersion: String?
}

struct FtpState: Decodable, Equatable, Sendable {
    var current: FtpValue?
    var history: [FtpValue]
}

struct FtpInput: Encodable, Sendable {
    var watts: Int
    var effectiveDate: String?
    var source: String
}

// MARK: - Workouts and recommendations

struct WorkoutStep: Decodable, Equatable, Identifiable, Sendable {
    var startS: Double
    var seconds: Double
    var startPct: Double
    var endPct: Double
    var zone: Int
    var label: String
    var watts: String?
    var description: String
    var id: Double { startS }
}

struct Workout: Decodable, Equatable, Identifiable, Sendable {
    var key: String
    var name: String
    var category: String
    var summary: String
    var purpose: String
    var seconds: Double
    var duration: String?
    var plannedIntensity: Double?
    var plannedLoad: Int?
    var ftp: Int?
    var steps: [WorkoutStep]?
    var outline: [String]?
    /// Only on alternatives: why you might choose this one instead.
    var why: String?
    var id: String { key }

    var isRest: Bool { key == "rest" }
}

struct EvidenceRide: Decodable, Equatable, Identifiable, Sendable {
    var activityId: Int
    var name: String
    var date: String
    var category: String
    var categoryLabel: String
    var basis: String
    var intensity: String?
    var duration: String?
    var detail: String
    var id: Int { activityId }
}

struct RuleInfo: Decodable, Equatable, Sendable {
    var id: String
    var name: String
    var version: String
}

struct DataSupport: Decodable, Equatable, Sendable {
    var level: String
    var detail: String
}

struct Recommendation: Decodable, Equatable, Identifiable, Sendable {
    var id: Int
    var rule: RuleInfo
    var workout: Workout
    var headline: String
    var reasons: [String]
    var evidence: [EvidenceRide]
    var limits: [String]
    var support: DataSupport
    var alternatives: [Workout]
    var response: String?
}

struct ScheduledWorkout: Decodable, Equatable, Identifiable, Sendable {
    var id: Int
    var date: String
    var when: String
    var workout: Workout?
    var fromRecommendation: Bool
}

struct NextWorkoutState: Decodable, Equatable, Sendable {
    var status: String  // "ready" or "needs_ftp"
    var engineVersion: String
    var today: String
    var ftp: FtpValue?
    var scheduled: [ScheduledWorkout]
    var recommendation: Recommendation?
    var message: String?
}

struct PlanInput: Encodable, Sendable {
    var workoutKey: String
    var date: String
    var recommendationId: Int?
}

extension Activity {
    /// Recorded samples exist, so the ride can be analysed.
    var analysable: Bool { hasSamples ?? false }
}
