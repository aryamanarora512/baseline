import Foundation
import Testing
@testable import Baseline

/// Decodes next-workout and ride-analysis responses recorded from the real API
/// (synthetic test account), so the app and server stay in agreement.
struct PlanningDecodingTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: Token.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    @Test func nextWorkoutDecodesWithItsExplanation() throws {
        let state = try APIClient.decoder.decode(NextWorkoutState.self, from: fixture("next-workout"))
        #expect(state.status == "ready")
        let recommendation = try #require(state.recommendation)
        #expect(recommendation.rule.id == "after-hard-session")
        #expect(recommendation.workout.key == "recovery_30")
        #expect(!recommendation.reasons.isEmpty)
        #expect(!recommendation.limits.isEmpty)
        #expect(recommendation.evidence.first?.category == "threshold")
        #expect(recommendation.alternatives.contains { $0.isRest })
        #expect(state.scheduled.first?.workout?.key == "forty_twenty")
        let steps = try #require(state.scheduled.first?.workout?.steps)
        #expect(steps.filter { $0.label == "40 s on" }.count == 24)
    }

    @Test func rideAnalysisDecodesChartsAndZones() throws {
        let analysis = try APIClient.decoder.decode(RideAnalysis.self, from: fixture("ride-analysis"))
        #expect(analysis.available)
        #expect(analysis.classification?.category == "threshold")
        #expect(analysis.powerZones?.count == 7)
        #expect(analysis.hrZones?.count == 5)
        let series = try #require(analysis.series)
        #expect(series.t.count == series.power?.count)
        #expect(series.t.count == series.heartRate?.count)
        #expect(analysis.decoupling?.available == false)  // intervals aren't steady enough
    }

    @Test func scheduleDatesAreCalendarArithmetic() {
        #expect(DateText.adding(days: 1, to: "2026-10-31") == "2026-11-01")
        #expect(DateText.adding(days: 1, to: "2026-12-31") == "2027-01-01")
        #expect(DateText.adding(days: 1, to: "2028-02-28") == "2028-02-29")
    }
}

private final class Token {}
