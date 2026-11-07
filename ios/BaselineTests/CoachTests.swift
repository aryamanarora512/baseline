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

    @Test func nextSessionCarriesItsTarget() throws {
        let state = try APIClient.decoder.decode(NextSessionState.self, from: fixture("next-session"))
        #expect(state.status == "ready")
        let next = try #require(state.session)
        #expect(!(next.target ?? "").isEmpty)
    }

    @Test func overviewIsTwoShortSentences() throws {
        let overview = try APIClient.decoder.decode(SportOverview.self, from: fixture("overview-cycling"))
        #expect(overview.sentences.count == 2)
        #expect(overview.sentences.allSatisfy { $0.split(separator: " ").count <= 20 })
    }

    @Test func powerTrendHasThreeSeriesOverTheSameWeeks() throws {
        let trend = try APIClient.decoder.decode(PowerTrend.self, from: fixture("power-trend"))
        #expect(trend.series.map(\.key) == ["zone2", "zone3", "weighted"])
        let weeks = trend.weeks.map(\.start)
        for series in trend.series {
            #expect(series.points.map(\.start) == weeks)
            #expect(series.available)
        }
        #expect(trend.ftp.estimate != nil)
        #expect(trend.zone2Target != nil)
        #expect((1...2).contains(trend.tips.count))
        // A week's real number is kept beside the smoothed curve.
        let points = try #require(trend.series.first?.points)
        let measured = points.filter { $0.value != nil && $0.trend != nil }
        #expect(!measured.isEmpty)
    }

    @Test func scheduleEncodesSnakeCase() throws {
        let input = WeeklyScheduleInput(days: [.init(weekday: 1, sessions: [.init(sport: "running", focus: "easy", minutes: 40, timeOfDay: "morning")])])
        let json = String(decoding: try APIClient.encoder.encode(input), as: UTF8.self)
        #expect(json.contains("\"time_of_day\":\"morning\""))
    }
}

private final class Token {}
