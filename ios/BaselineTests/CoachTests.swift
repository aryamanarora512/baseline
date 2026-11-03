import Foundation
import Testing
@testable import Baseline

/// Schedule, next session, overview, and power trend responses, recorded from
/// the real API (a separate test account with a synthetic year).
struct CoachTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: Token.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    @Test func weekHasSevenDays() throws {
        let week = try APIClient.decoder.decode(WeeklySchedule.self, from: fixture("schedule-week"))
        #expect(week.days.map(\.weekday) == Array(0...6))
        #expect(week.days.allSatisfy { $0.sessions.allSatisfy { $0.title != nil } })
    }

    @Test func nextSessionCarriesAdvice() throws {
        let state = try APIClient.decoder.decode(NextSessionState.self, from: fixture("next-session"))
        #expect(state.status == "ready")
        let next = try #require(state.session)
        #expect(!(next.advice ?? "").isEmpty)
    }

    @Test func overviewIsTwoShortSentences() throws {
        let overview = try APIClient.decoder.decode(SportOverview.self, from: fixture("overview-cycling"))
        #expect(overview.sentences.count == 2)
        #expect(overview.sentences.allSatisfy { $0.split(separator: " ").count <= 20 })
    }

    @Test func powerTrendDecodes() throws {
        let trend = try APIClient.decoder.decode(PowerTrend.self, from: fixture("power-trend"))
        #expect(!trend.points.isEmpty)
        #expect(trend.ftpText.hasPrefix("FTP"))
        #expect(!trend.projection.text.isEmpty)
    }

    @Test func scheduleEncodesSnakeCase() throws {
        let input = WeeklyScheduleInput(days: [.init(weekday: 1, sessions: [.init(sport: "running", focus: "easy", minutes: 40, timeOfDay: "morning")])])
        let json = String(decoding: try APIClient.encoder.encode(input), as: UTF8.self)
        #expect(json.contains("\"time_of_day\":\"morning\""))
    }
}

private final class Token {}
