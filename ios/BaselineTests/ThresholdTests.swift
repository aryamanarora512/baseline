import Foundation
import Testing
@testable import Baseline

/// Training-zone responses recorded from the real API (a separate test account
/// with synthetic rides), so the app and server stay in agreement.
struct ThresholdTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: Token.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    @Test func overviewDecodesWithZones() throws {
        let overview = try APIClient.decoder.decode(ThresholdOverview.self, from: fixture("thresholds"))
        #expect(overview.ftp?.watts == 240)
        #expect(overview.thresholdHr == 165)
        #expect(overview.hrZones?.count == 5)
        #expect(overview.powerZones?.count == 7)
        #expect(overview.hrZones?.first?.lower == nil)  // zone 1 has no lower bound
    }

    @Test func ftpTrendsDecodeWithMarkersAndHistory() throws {
        let trends = try APIClient.decoder.decode(ThresholdTrends.self, from: fixture("thresholds-ftp"))
        #expect(trends.markers.map(\.key) == ["best_20min", "best_5min", "power_at_hr", "zone2_power"])
        let best = try #require(trends.markers.first)
        #expect(!best.points.isEmpty)
        #expect(best.points.allSatisfy { $0.day != nil })
        #expect(trends.settingHistory.first?.value == 240)
        #expect(trends.estimate != nil)
        #expect(trends.zones?.count == 7)
    }

    @Test func readableDates() {
        #expect(DateText.readable("2026-09-01") == "Sep 1, 2026")
        #expect(DateText.readable("not a date") == "not a date")
    }
}

private final class Token {}
