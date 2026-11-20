import Foundation

// Shapes of the JSON the Django API sends and accepts. Property names are
// camelCase here; the API client converts to and from the server's snake_case.

/// What a person chooses in sport selection. Triathlon is a combined view, not a raw activity type.
enum Sport: String, Codable, CaseIterable, Identifiable, Sendable {
    case cycling, running, strength, triathlon

    var id: String { rawValue }
    var view: SportView { SportView(rawValue: rawValue)! }
}

/// A sport view the app can show. The server decides which ones are visible.
enum SportView: String, Codable, Identifiable, Sendable {
    case cycling, running, strength, swimming, triathlon

    var id: String { rawValue }

    var label: String {
        switch self {
        case .cycling: "Cycling"
        case .running: "Running"
        case .strength: "Weightlifting"
        case .swimming: "Swimming"
        case .triathlon: "Triathlon"
        }
    }
}

enum DistanceUnit: String, Codable, CaseIterable, Sendable {
    case km, mi
}

enum WeightUnit: String, Codable, CaseIterable, Sendable {
    case kg, lb
}

enum SwimUnit: String, Codable, CaseIterable, Sendable {
    case yd, m
}

enum WeekStart: String, Codable, CaseIterable, Sendable {
    case monday, sunday
}

struct Profile: Codable, Equatable, Sendable {
    var displayName: String
    /// IANA name used to display dates. Stored instants are always UTC.
    var timeZone: String
    var distanceUnit: DistanceUnit
    var weightUnit: WeightUnit
    var swimUnit: SwimUnit
    var weekStart: WeekStart
    var goal: String
    /// Heart rate the athlete can hold for about an hour; anchors heart-rate zones.
    var thresholdHr: Int?
    /// Highest heart rate the athlete knows they reach; shown as "% of max" beside the zones.
    var maxHr: Int?
    /// Empty until the person chooses a main sport.
    var primarySport: String
    var additionalSports: [Sport]
    var powerliftingEmphasis: Bool
    var setupComplete: Bool
    /// Derived on the server from the selected sports, main sport first.
    var views: [SportView]

    var primary: Sport? { Sport(rawValue: primarySport) }
}

struct Account: Codable, Equatable, Sendable {
    var email: String
    var dateJoined: Date
    var profile: Profile
}

/// Returned by sign-up and login. The token is shown once and then lives in the Keychain.
struct SignedIn: Decodable, Sendable {
    let token: String
    let expiry: Date?
    let account: Account
}

/// A partial profile update. Only non-nil fields are sent.
struct ProfileChanges: Encodable, Sendable {
    var displayName: String?
    var timeZone: String?
    var distanceUnit: DistanceUnit?
    var weightUnit: WeightUnit?
    var swimUnit: SwimUnit?
    var weekStart: WeekStart?
    var goal: String?
    var thresholdHr: Int?
    var primarySport: Sport?
    var additionalSports: [Sport]?
    var powerliftingEmphasis: Bool?
    var setupComplete: Bool?
}

enum SetupStep: Hashable, Sendable {
    /// `measurements` is stored on this device only; the server never reports it as pending.
    case profile, sports, measurements, data
}

extension Profile {
    /// The first setup step this person hasn't finished, or nil when setup is done. Finished
    /// setup wins: the conversation lets someone skip their name.
    var pendingSetupStep: SetupStep? {
        if setupComplete { return nil }
        if displayName.isEmpty { return .profile }
        if primary == nil { return .sports }
        return .data
    }
}
