import Foundation
import Testing
@testable import Baseline

/// The dial's arithmetic, set suggestions, and weightlifting responses recorded
/// from the real API (a separate test account with example sessions).
struct StrengthTests {
    private func fixture(_ name: String) throws -> Data {
        let url = try #require(Bundle(for: Token.self).url(forResource: name, withExtension: "json"))
        return try Data(contentsOf: url)
    }

    // MARK: Dial

    @Test func poundsSnapToTwoAndAHalf() {
        let scale = DialScale.weight(.lb, bodyweight: false)
        #expect(scale.clamp(136) == 135)
        #expect(scale.clamp(136.3) == 137.5)
        #expect(scale.value(at: scale.index(for: 225)) == 225)
        #expect(scale.clamp(-10) == 0)
        #expect(scale.clamp(5000) == 1000)
    }

    @Test func kilogramsSnapToHalves() {
        let scale = DialScale.weight(.kg, bodyweight: false)
        #expect(scale.clamp(61.2) == 61)
        #expect(scale.clamp(61.3) == 61.5)
    }

    @Test func ticksAreLabelledByValue() {
        // Reps start at 1, so labels must still land on 5, 10, 15 rather than 1, 6, 11.
        let reps = DialScale.reps
        #expect(reps.isLabelled(reps.index(for: 5)))
        #expect(!reps.isLabelled(reps.index(for: 6)))
        let pounds = DialScale.weight(.lb, bodyweight: false)
        #expect(pounds.isLabelled(pounds.index(for: 225)))
        #expect(pounds.isMid(pounds.index(for: 135)))
        #expect(!pounds.isMid(pounds.index(for: 137.5)))
    }

    // MARK: Suggestions

    private func exercise(_ equipment: String, sets: [DraftSet] = []) -> DraftExercise {
        let info = ExerciseInfo(key: "x", name: "X", primary: [], secondary: [], equipment: equipment,
                                bodyweight: equipment == "bodyweight", howToLog: "")
        return DraftExercise(info: info, last: nil, sets: sets)
    }

    @Test func newSetRepeatsThePreviousOne() {
        let squat = exercise("barbell", sets: [DraftSet(weight: 185, reps: 5)])
        let next = squat.suggestion(unit: .lb)
        #expect(next.weight == 185 && next.reps == 5)
    }

    @Test func firstEverSetStartsFromAnEmptyBarOrBodyWeight() {
        #expect(exercise("barbell").suggestion(unit: .lb).weight == 45)
        #expect(exercise("barbell").suggestion(unit: .kg).weight == 20)
        #expect(exercise("dumbbell").suggestion(unit: .lb).weight == 20)
        let pullUp = exercise("bodyweight").suggestion(unit: .lb)
        #expect(pullUp.weight == 0 && pullUp.reps == 8)
    }

    @Test func setTextNamesBodyWeightAndAddedLoad() {
        #expect(WeightText.set(DraftSet(weight: 0, reps: 10), unit: .lb, bodyweight: true) == "Body weight × 10")
        #expect(WeightText.set(DraftSet(weight: 25, reps: 6), unit: .lb, bodyweight: true) == "+25 lb × 6")
        #expect(WeightText.set(DraftSet(weight: 132.5, reps: 8), unit: .lb, bodyweight: false) == "132.5 lb × 8")
    }

    // MARK: API contract

    @Test func catalogDecodesWithLastSession() throws {
        let catalog = try APIClient.decoder.decode(ExerciseCatalog.self, from: fixture("strength-exercises"))
        #expect(catalog.weightUnit == .lb)
        #expect(catalog.exercises.prefix(5).map(\.id) == ["squat", "pull_up", "nordic_curl", "shoulder_press", "row"])
        let squat = try #require(catalog.exercises.first)
        #expect(squat.last?.sets.isEmpty == false)
        #expect(catalog.exercises.first { $0.id == "pull_up" }?.info.bodyweight == true)
    }

    @Test func overviewAndExerciseProgressDecode() throws {
        let overview = try APIClient.decoder.decode(StrengthOverview.self, from: fixture("strength-overview"))
        #expect(!overview.exercises.isEmpty)
        #expect(overview.exercises.allSatisfy { $0.sparkline.count <= 12 })

        let squat = try APIClient.decoder.decode(ExerciseProgress.self, from: fixture("strength-squat"))
        #expect(squat.metric.key == "e1rm")
        #expect(squat.metrics.map(\.key) == ["e1rm", "heaviest", "volume"])
        #expect(squat.headline != nil)
        #expect(squat.points.allSatisfy { $0.day != nil })
        #expect(squat.history.first?.activityId == squat.points.last?.activityId)
    }

    @Test func activityCarriesItsSets() throws {
        let list = try APIClient.decoder.decode(ActivityList.self, from: fixture("strength-activities"))
        let session = try #require(list.results.first)
        let detail = try #require(session.strength)
        #expect(detail.setCount == detail.exercises.reduce(0) { $0 + $1.sets.count })
        #expect(session.distanceM == nil)
    }
}

private final class Token {}
