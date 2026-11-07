import Foundation

// Training zones as the API returns them: the athlete's FTP, threshold heart
// rate, and maximum heart rate, the zones they produce, and ride markers that
// show how each one is moving. Every number is calculated on the server.

/// Which setting a detail screen is about.
enum ThresholdMetric: String, Hashable, Sendable, CaseIterable {
    case ftp
    case thresholdHr = "threshold_hr"
    case maxHr = "max_hr"

    var title: String {
        switch self {
        case .ftp: "FTP"
        case .thresholdHr: "Heart rate threshold (LTHR)"
        case .maxHr: "Maximal heart rate (MHR)"
        }
    }

    var unit: String { self == .ftp ? "W" : "bpm" }
}

struct ZoneBand: Decodable, Identifiable, Equatable, Sendable {
    var zone: Int
    var label: String
    var lower: Int?
    var upper: Int?
    var range: String
    var ofThreshold: String
    var ofMax: String?
    var id: Int { zone }
}

struct ThresholdOverview: Decodable, Sendable {
    var ftp: FtpValue?
    var thresholdHr: Int?
    var maxHr: Int?
    var hrZones: [ZoneBand]?
    var powerZones: [ZoneBand]?
}

struct ThresholdTrends: Decodable, Sendable {
    struct RangeOption: Decodable, Identifiable, Sendable {
        var key: String
        var label: String
        var id: String { key }
    }

    struct SettingStep: Decodable, Sendable {
        var date: String
        var value: Int
    }

    struct Estimate: Decodable, Sendable {
        var value: Int
        var display: String
        var explanation: String
        var comparison: String?
        /// The ride it came from; nil when it comes from many rides.
        var activityId: Int?
    }

    var metric: String
    var range: String
    var rangeLabel: String
    var ranges: [RangeOption]
    var hrTarget: Int
    var markers: [TrendMarker]
    var ridesInRange: Int
    var estimate: Estimate?
    var calculationVersion: String
    var current: Int?
    var settingHistory: [SettingStep]
    var zones: [ZoneBand]?
}

struct TrendMarker: Decodable, Identifiable, Sendable {
    struct Summary: Decodable, Sendable {
        var latest: String
        var best: String
        var change: String?
    }

    var key: String
    var label: String
    var unit: String
    var definition: String
    var points: [TrendPoint]
    var summary: Summary?
    var missing: Int
    var missingReason: String?
    var id: String { key }
}

/// One ride's value for a marker. Rides without the data aren't points at all.
struct TrendPoint: Decodable, Identifiable, Sendable {
    var activityId: Int
    var date: String
    var label: String
    var name: String
    var value: Double
    var display: String
    var id: Int { activityId }
    var day: Date? { DateText.day(date) }
}
