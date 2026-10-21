import Foundation
import Testing
@testable import Baseline

/// Decodes responses recorded from the real Django API (BaselineTests/Fixtures),
/// so a change to the server's JSON shape fails here instead of on a phone.
struct ProgressDecodingTests {
    private func fixture(_ name: String) throws -> Data {
        let bundle = Bundle(for: BundleToken.self)
        let url = try #require(bundle.url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    @Test func swimPaceSeriesDecodes() throws {
        let series = try APIClient.decoder.decode(ProgressSeries.self, from: fixture("progress-swimming-pace"))
        #expect(series.metric.kind == "pace")
        #expect(series.metric.unit == "/100 yd")
        #expect(series.weeks.count == 8)
        #expect(series.weeks.last?.inProgress == true)
        #expect(series.contexts.first?.label == "25 yd pool")
        #expect(series.weeks.contains { $0.display == "1:20 /100 yd" })  // 8 lengths × 20 s, drills excluded
        let pace = try #require(series.metrics.first { $0.key == "pace" })
        #expect(pace.available)
    }

    @Test func triathlonSeriesKeepsDisciplinesSeparate() throws {
        let series = try APIClient.decoder.decode(ProgressSeries.self, from: fixture("progress-triathlon-time"))
        #expect(series.metric.kind == "stacked")
        let week = try #require(series.weeks.first { $0.status == "recorded" })
        #expect(week.segments.map(\.label) == ["Swim", "Bike", "Run"])
        #expect(series.summaries.map(\.key) == ["swimming", "cycling", "running"])
    }

    @Test func activitiesDecodeWithProvenance() throws {
        let list = try APIClient.decoder.decode(ActivityList.self, from: fixture("activities"))
        #expect(list.count == 2)
        let swim = try #require(list.results.first { $0.sport == "swimming" })
        #expect(swim.display.pool == "25 yd pool")
        #expect(swim.sourceDetail.label == "Imported FIT file")
        #expect(!swim.qualityNotes.isEmpty)
    }

    @Test func progressQueryOmitsAnUnsetMetric() {
        let query = ProgressQuery(sport: "cycling", metric: "", range: "12w", includeIndoor: false)
        #expect(query.items["metric"] == nil)
        #expect(query.items["include_indoor"] == "false")
    }
}

private final class BundleToken {}
