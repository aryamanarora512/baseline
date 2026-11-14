import Foundation

/// The line at the top of Today. It answers what today actually is (a hard session, an easy
/// one, a rest day, a session already done) and varies from day to day, but holds still
/// through the day so it doesn't change every time the screen reloads. Marking the session
/// done moves it to a different set of lines.
enum TodayGreeting {
    static func line(for state: TodayState, name: String?) -> String {
        let lines = candidates(for: state)
        let seed = state.date.unicodeScalars.reduce(0) { ($0 &* 31 &+ Int($1.value)) & 0x7FFF_FFFF }
        return fill(lines[seed % lines.count], name: name)
    }

    /// "{, name}" becomes ", Aryaman", or nothing when there's no name to use.
    static func fill(_ line: String, name: String?) -> String {
        line.replacingOccurrences(of: "{, name}", with: name.map { ", \($0)" } ?? "")
    }

    /// The first word of the profile's display name, if it has one.
    static func firstName(_ displayName: String?) -> String? {
        let first = displayName?.split(separator: " ").first.map(String.init)
        return first?.isEmpty == false ? first : nil
    }

    static func candidates(for state: TodayState) -> [String] {
        switch state.status {
        case "no_plan":
            return ["Let's build your week{, name}.", "Ready when you are{, name}."]
        case "finished":
            return ["Block done. Well earned{, name}.", "That's the block finished{, name}. Nice work."]
        default:
            break
        }
        if let open = state.openToday {
            return forSession(open)
        }
        if let finished = state.finishedToday {
            if finished.state == "skipped" {
                return ["Fresh start tomorrow{, name}.", "Rest today. Go again tomorrow{, name}."]
            }
            var lines = ["Done for today. Nice work{, name}.", "Session in the bank{, name}.", "Good work today{, name}. Rest up."]
            if let week = state.week, week.planned > 0 {
                lines.append("That's \(week.done) of \(week.planned) this week{, name}.")
            }
            return lines
        }
        var rest = ["Rest day{, name}. Your legs will thank you.", "Recovery is training too{, name}.", "Put your feet up today{, name}."]
        if let next = state.upcoming.first, next.dayLabel == "Tomorrow" {
            rest.append("A quiet day. \(next.title) tomorrow{, name}.")
        }
        return rest
    }

    private static func forSession(_ session: PlanSession) -> [String] {
        let title = session.title
        if session.sport == "strength" {
            return ["Lifting today{, name}. Make every rep clean.", "Strength day. Quality over load{, name}.",
                    "\(title) today. Strong and steady{, name}."]
        }
        if session.templateKey.hasSuffix("_long") {
            return ["\(title) today. Start slower than you think{, name}.", "A long one today{, name}. Settle in early.",
                    "\(title) today. Easy and patient wins it{, name}."]
        }
        if session.intensity == "hard" {
            return ["You're going to crush it today{, name}.", "\(title) today. You've got this{, name}.",
                    "Big session today{, name}. Steady wins it.", "Time to work{, name}."]
        }
        let noun = session.sport == "cycling" ? "ride" : session.sport == "running" ? "run" : "session"
        return ["\(title) today. Keep it easy{, name}.", "Easy does it today{, name}.",
                "A gentle \(noun) today{, name}. Enjoy it."]
    }
}
