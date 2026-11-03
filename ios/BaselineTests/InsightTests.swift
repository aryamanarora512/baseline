import Foundation
import Testing
import UIKit

@testable import Baseline

/// The training page's responses, recorded from the real API (a separate test
/// account with a synthetic year), so the app and server stay in agreement.
struct InsightTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: Token.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    @Test func calendarIsEightWeeksEndingToday() throws {
        let calendar = try APIClient.decoder.decode(TrainingCalendar.self, from: fixture("training-calendar"))
        #expect(calendar.windowWeeks == 8)
        #expect((50...56).contains(calendar.days.count))  // 7 whole weeks plus this week so far
        #expect(calendar.days.first?.date == calendar.firstDay)
        #expect(calendar.days.last?.date == calendar.today)
        #expect(calendar.days.allSatisfy { (0...1).contains($0.shade) })
        for day in calendar.days where day.sessions > 0 {
            #expect(day.points == day.items.compactMap(\.points).reduce(0, +))
            #expect(day.items.map { $0.points ?? 0 } == day.items.map { $0.points ?? 0 }.sorted(by: >))  // hardest first
        }
        #expect(calendar.summary.activeDays > 0)
        #expect(calendar.summary.lastWeekHours > 0)
    }

    @Test func effortColourGetsBrighterWithShade() {
        func brightness(_ shade: Double) -> Double {
            let components = UIColor(EffortColor.color(shade)).cgColor.components ?? [0, 0, 0]
            return Double(components.prefix(3).reduce(0, +))
        }
        #expect(brightness(0.2) < brightness(0.5))
        #expect(brightness(0.5) < brightness(1.0))
    }

    @Test func powerCurveHasFingerprintTiles() throws {
        let curve = try APIClient.decoder.decode(PowerCurve.self, from: fixture("power-curve"))
        #expect(curve.fingerprint.map(\.seconds) == [5, 60, 300, 1200])
        #expect(curve.points.map(\.seconds) == curve.points.map(\.seconds).sorted())
        #expect(!curve.points.isEmpty)
    }

    @Test func runningTriathlonAndBlocksDecode() throws {
        let running = try APIClient.decoder.decode(RunningExplorer.self, from: fixture("running-explorer"))
        #expect(running.points.allSatisfy { (0...1).contains($0.recency) })
        let balance = try APIClient.decoder.decode(TriathlonBalance.self, from: fixture("triathlon-balance"))
        #expect(balance.shares.map(\.sport) == ["swimming", "cycling", "running"])
        #expect(abs(balance.shares.map(\.share).reduce(0, +) - 1) < 0.01)
        let blocks = try APIClient.decoder.decode(BlockComparison.self, from: fixture("blocks-compare"))
        #expect(!blocks.sports.isEmpty)
    }

    @Test func strengthRecordsDecode() throws {
        let squat = try APIClient.decoder.decode(ExerciseProgress.self, from: fixture("strength-squat"))
        #expect(squat.repRecords?.map(\.reps) == [1, 3, 5, 8, 10])
        let overview = try APIClient.decoder.decode(StrengthOverview.self, from: fixture("strength-overview"))
        #expect(!overview.recentRecords.isEmpty)
    }
}

private final class Token {}
