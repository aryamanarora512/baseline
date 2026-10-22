import Foundation

/// An answer the athlete may not know. "Not sure" is recorded as such, never
/// filled in with a typical value, so later analysis can tell unknown from known.
enum Answer<Value: Codable & Equatable & Sendable>: Codable, Equatable, Sendable {
    case value(Value)
    case notSure

    var known: Value? {
        if case .value(let value) = self { return value }
        return nil
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let text = try? container.decode(String.self), text == "not_sure" {
            self = .notSure
        } else {
            self = .value(try container.decode(Value.self))
        }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .value(let value): try container.encode(value)
        case .notSure: try container.encode("not_sure")
        }
    }
}

enum BikeType: String, Codable, CaseIterable, Identifiable, Sendable {
    case road, triathlon, gravel, mountain, indoorTrainer = "indoor_trainer", other

    var id: String { rawValue }
    var label: String {
        switch self {
        case .road: "Road"
        case .triathlon: "Triathlon / TT"
        case .gravel: "Gravel"
        case .mountain: "Mountain"
        case .indoorTrainer: "Indoor trainer only"
        case .other: "Other"
        }
    }
}

struct BikeSetup: Codable, Equatable, Sendable {
    var type: BikeType
    var crankLengthMm: Answer<Double>
}

/// Body and equipment measurements, stored only on this device (see MeasurementStore).
/// All values are metric; the form converts from the athlete's units.
struct BodyMeasurements: Codable, Equatable, Sendable {
    var heightCm: Double
    var weightKg: Double
    /// Birth year rather than age, so the age stays right as years pass.
    var birthYear: Int
    var restingHeartRate: Answer<Int>
    var inseamCm: Answer<Double>
    /// Only asked when cycling or triathlon is one of the athlete's sports.
    var bike: BikeSetup?
    var updatedAt: Date
    var version = 1
}

/// Validation messages, one per form field.
struct MeasurementErrors: Error, Equatable {
    var fields: [String: String]
}

/// What the measurements form holds while editing: text exactly as typed.
/// `build` validates and converts it; kept separate from the view so it can be tested.
struct MeasurementDraft: Equatable {
    var imperial = false
    var heightCm = ""
    var heightFeet = ""
    var heightInches = ""
    var weight = ""
    var weightInPounds = false
    var birthYear = ""
    var restingHeartRate = ""
    var restingHeartRateUnknown = false
    var inseam = ""
    var inseamUnknown = false
    var bikeType: BikeType?
    var crankLength: Double?
    var crankUnknown = false

    static let crankLengths: [Double] = [150, 155, 160, 165, 167.5, 170, 172.5, 175, 177.5, 180]
    static let cmPerInch = 2.54
    static let kgPerPound = 0.45359237

    init(imperial: Bool, weightInPounds: Bool) {
        self.imperial = imperial
        self.weightInPounds = weightInPounds
    }

    /// Fills the draft from saved measurements, shown in the athlete's units.
    init(_ saved: BodyMeasurements, imperial: Bool, weightInPounds: Bool) {
        self.init(imperial: imperial, weightInPounds: weightInPounds)
        if imperial {
            let inches = (saved.heightCm / Self.cmPerInch).rounded()
            heightFeet = Self.text(floor(inches / 12))
            heightInches = Self.text(inches.truncatingRemainder(dividingBy: 12))
        } else {
            heightCm = Self.text(saved.heightCm)
        }
        weight = Self.text(weightInPounds ? saved.weightKg / Self.kgPerPound : saved.weightKg, decimals: 1)
        birthYear = String(saved.birthYear)
        switch saved.restingHeartRate {
        case .value(let bpm): restingHeartRate = String(bpm)
        case .notSure: restingHeartRateUnknown = true
        }
        switch saved.inseamCm {
        case .value(let cm): inseam = Self.text(imperial ? cm / Self.cmPerInch : cm, decimals: 1)
        case .notSure: inseamUnknown = true
        }
        if let bike = saved.bike {
            bikeType = bike.type
            switch bike.crankLengthMm {
            case .value(let mm): crankLength = mm
            case .notSure: crankUnknown = true
            }
        }
    }

    /// Valid measurements, or an error message per field (keyed like the form's fields).
    func build(askBike: Bool, currentYear: Int, now: Date = Date()) -> Result<BodyMeasurements, MeasurementErrors> {
        var errors: [String: String] = [:]

        var heightCm: Double?
        if imperial {
            if let feet = Self.number(heightFeet), let inches = Self.number(heightInches.isEmpty ? "0" : heightInches), inches < 12 {
                heightCm = (feet * 12 + inches) * Self.cmPerInch
            }
        } else {
            heightCm = Self.number(self.heightCm)
        }
        if let value = heightCm, !(100...250).contains(value) { heightCm = nil }
        if heightCm == nil { errors["height"] = imperial ? "Enter your height in feet and inches." : "Enter your height in centimetres (100–250)." }

        var weightKg = Self.number(weight).map { weightInPounds ? $0 * Self.kgPerPound : $0 }
        if let value = weightKg, !(25...300).contains(value) { weightKg = nil }
        if weightKg == nil { errors["weight"] = "Enter your weight in \(weightInPounds ? "pounds" : "kilograms")." }

        let oldest = currentYear - 100, youngest = currentYear - 13
        let year = Int(birthYear.trimmingCharacters(in: .whitespaces))
        if year == nil || !(oldest...youngest).contains(year!) {
            errors["birthYear"] = "Enter a year between \(oldest) and \(youngest). Baseline is for people 13 and older."
        }

        var heartRate: Answer<Int>?
        if restingHeartRateUnknown {
            heartRate = .notSure
        } else if let bpm = Int(restingHeartRate.trimmingCharacters(in: .whitespaces)), (25...120).contains(bpm) {
            heartRate = .value(bpm)
        } else {
            errors["restingHeartRate"] = "Enter beats per minute (25–120), or choose “Not sure”."
        }

        var inseamCm: Answer<Double>?
        if inseamUnknown {
            inseamCm = .notSure
        } else if let value = Self.number(inseam).map({ imperial ? $0 * Self.cmPerInch : $0 }), (40...120).contains(value) {
            inseamCm = .value(value)
        } else {
            errors["inseam"] = "Enter your inseam in \(imperial ? "inches" : "centimetres"), or choose “Not sure”."
        }

        var bike: BikeSetup?
        if askBike {
            if bikeType == nil { errors["bikeType"] = "Choose the bike you ride most, or “Other”." }
            if crankLength == nil && !crankUnknown { errors["crank"] = "Choose a crank length, or “Not sure”." }
            if let bikeType, crankLength != nil || crankUnknown {
                bike = BikeSetup(type: bikeType, crankLengthMm: crankUnknown ? .notSure : .value(crankLength!))
            }
        }

        guard errors.isEmpty, let heightCm, let weightKg, let year, let heartRate, let inseamCm else {
            return .failure(MeasurementErrors(fields: errors))
        }
        return .success(BodyMeasurements(
            heightCm: (heightCm * 10).rounded() / 10, weightKg: (weightKg * 10).rounded() / 10, birthYear: year,
            restingHeartRate: heartRate, inseamCm: inseamCm, bike: bike, updatedAt: now
        ))
    }

    static func number(_ text: String) -> Double? {
        let cleaned = text.trimmingCharacters(in: .whitespaces).replacingOccurrences(of: ",", with: ".")
        guard !cleaned.isEmpty, let value = Double(cleaned), value.isFinite else { return nil }
        return value
    }

    static func text(_ value: Double, decimals: Int = 1) -> String {
        value.formatted(.number.precision(.fractionLength(0...decimals)).grouping(.never))
    }
}
