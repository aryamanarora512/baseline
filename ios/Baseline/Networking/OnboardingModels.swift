import Foundation

// The first conversation with the coach, as the API describes it. The server owns the
// questions, reads typed answers, and turns the open answer into a setup; the app asks,
// shows, and saves only what the athlete confirms.

/// An answer's value: a number, a word, a list of either, or "not sure".
enum OnboardingValue: Codable, Hashable, Sendable {
    case number(Int)
    case text(String)
    case numbers([Int])
    case texts([String])
    case none

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .none
        } else if let number = try? container.decode(Int.self) {
            self = .number(number)
        } else if let text = try? container.decode(String.self) {
            self = .text(text)
        } else if let numbers = try? container.decode([Int].self) {
            self = .numbers(numbers)
        } else {
            self = .texts(try container.decode([String].self))
        }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .number(let number): try container.encode(number)
        case .text(let text): try container.encode(text)
        case .numbers(let numbers): try container.encode(numbers)
        case .texts(let texts): try container.encode(texts)
        case .none: try container.encodeNil()
        }
    }

    var number: Int? { if case .number(let n) = self { n } else { nil } }
    var text: String? { if case .text(let t) = self { t } else { nil } }
}

struct OnboardingScript: Decodable, Sendable {
    struct Option: Decodable, Hashable, Sendable {
        var value: OnboardingValue
        var label: String
        var detail: String?
    }

    struct Question: Decodable, Hashable, Identifiable, Sendable {
        var key: String
        var prompt: String
        var detail: String?
        var placeholder: String?
        var optional: Bool
        var multiple: Bool
        var options: [Option]
        /// Asked only when an earlier answer includes this value, such as lifting for "Where do you lift?".
        var onlyIf: [String: String]?
        /// Said under the question, such as the model not running.
        var note: String?
        var id: String { key }

        enum CodingKeys: String, CodingKey { case key, prompt, detail, placeholder, optional, multiple, options, onlyIf, note }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            key = try c.decode(String.self, forKey: .key)
            prompt = try c.decode(String.self, forKey: .prompt)
            detail = try c.decodeIfPresent(String.self, forKey: .detail)
            placeholder = try c.decodeIfPresent(String.self, forKey: .placeholder)
            optional = try c.decodeIfPresent(Bool.self, forKey: .optional) ?? false
            multiple = try c.decodeIfPresent(Bool.self, forKey: .multiple) ?? false
            options = try c.decodeIfPresent([Option].self, forKey: .options) ?? []
            onlyIf = try c.decodeIfPresent([String: String].self, forKey: .onlyIf)
            note = try c.decodeIfPresent(String.self, forKey: .note)
        }
    }

    var intro: String
    var questions: [Question]
    var openQuestion: Question
    var modelAvailable: Bool
}

/// The server's reading of one typed answer: a value, a question to ask again, or, for an
/// age under 13, a stop.
struct OnboardingTypedAnswer: Decodable, Sendable {
    var ok: Bool
    var value: OnboardingValue?
    var label: String?
    var askAgain: String?
    var blocked: Bool?
    var message: String?
}

/// Everything asked before the open question, in the server's terms.
struct OnboardingAnswers: Encodable, Equatable, Sendable {
    var name = ""
    var age: Int?
    var sports: [String] = []
    var experience = "some"
    var recentSessionsPerWeek: Int?
    var weeklyMinutes = 0
    var days: [Int] = []
    /// Empty when they don't lift, or haven't said where.
    var equipment = ""

    /// Records one answer under its question's key.
    mutating func set(_ key: String, _ value: OnboardingValue) {
        switch (key, value) {
        case ("name", .text(let text)): name = text
        case ("age", .number(let number)): age = number
        case ("sports", .texts(let list)): sports = list
        case ("experience", .text(let text)): experience = text
        case ("sessions", .number(let number)): recentSessionsPerWeek = number
        case ("sessions", .none): recentSessionsPerWeek = nil
        case ("days", .numbers(let list)): days = list.sorted()
        case ("time", .number(let number)): weeklyMinutes = number
        case ("equipment", .text(let text)): equipment = text
        default: break
        }
    }

    /// Clears an answer when the athlete goes back to change it.
    mutating func clear(_ key: String) {
        switch key {
        case "name": name = ""
        case "age": age = nil
        case "sports": sports = []
        case "experience": experience = "some"
        case "sessions": recentSessionsPerWeek = nil
        case "days": days = []
        case "time": weeklyMinutes = 0
        case "equipment": equipment = ""
        default: break
        }
    }

    /// Whether a question applies, given the answers so far.
    func asks(_ question: OnboardingScript.Question) -> Bool {
        guard let condition = question.onlyIf else { return true }
        return condition.allSatisfy { key, value in key == "sports" ? sports.contains(value) : true }
    }
}

struct OnboardingResult: Decodable, Sendable {
    struct Heard: Decodable, Hashable, Identifiable, Sendable {
        var topic: String
        var text: String
        /// The athlete's own words this came from, when there are any.
        var quote: String?
        /// The part of the setup it changes, so tapping it opens that question.
        var field: String?
        var id: String { topic + text }
    }

    struct Choice: Decodable, Hashable, Identifiable, Sendable {
        var value: String
        var label: String
        var id: String { value }
    }

    struct FollowUp: Decodable, Sendable {
        var key: String
        var options: [Choice]
    }

    struct Safety: Decodable, Equatable, Sendable {
        var text: String
        var quote: String
        var urgent: Bool
    }

    struct ProfileDraft: Decodable, Equatable, Sendable {
        var displayName: String
        var primarySport: String
        var additionalSports: [String]
    }

    /// "ready"; "conversation" when the coach asked something (the summary is ready too, if
    /// they'd rather see it); or "choose_main" and "choose_goal", which offer answers to tap.
    var status: String
    var input: TrainingSetupInput?
    var profile: ProfileDraft?
    var heard: [Heard]
    var notes: [String]
    var reply: String
    var followUp: FollowUp?
    var safety: Safety?
    var readBy: String
    /// The model that wrote the reply, when one did.
    var replyBy: String?
    var modelAvailable: Bool
}

struct OnboardingAnswerRequest: Encodable, Sendable {
    var key: String
    var text: String
    var days: [Int]?
}

struct OnboardingInterpretRequest: Encodable, Sendable {
    var answers: OnboardingAnswers
    /// The athlete's latest words.
    var text: String
    var mainGoal: String?
    /// Everything said since the open question, before `text`. Never stored by the server.
    var history: [ConversationTurn] = []
}

enum OnboardingText {
    /// "{, name}" becomes ", Sam", or nothing without a name. The server writes prompts this way.
    static func fill(_ line: String, name: String?) -> String {
        let name = name?.trimmingCharacters(in: .whitespaces)
        return line.replacingOccurrences(of: "{, name}", with: (name?.isEmpty == false) ? ", \(name!)" : "")
    }
}
