import Foundation
import Testing
@testable import Baseline

struct MeasurementDraftTests {
    private func metricDraft() -> MeasurementDraft {
        var draft = MeasurementDraft(imperial: false, weightInPounds: false)
        draft.heightCm = "178"
        draft.weight = "72.5"
        draft.birthYear = "2004"
        draft.restingHeartRate = "52"
        draft.inseam = "84"
        draft.bikeType = .triathlon
        draft.crankLength = 172.5
        return draft
    }

    @Test func validMetricAnswersBuild() throws {
        let built = try metricDraft().build(askBike: true, currentYear: 2026).get()
        #expect(built.heightCm == 178)
        #expect(built.weightKg == 72.5)
        #expect(built.restingHeartRate == .value(52))
        #expect(built.bike == BikeSetup(type: .triathlon, crankLengthMm: .value(172.5)))
    }

    @Test func imperialUnitsConvertToMetric() throws {
        var draft = MeasurementDraft(imperial: true, weightInPounds: true)
        draft.heightFeet = "5"; draft.heightInches = "10"
        draft.weight = "160"
        draft.birthYear = "1990"
        draft.restingHeartRateUnknown = true
        draft.inseam = "32"
        let built = try draft.build(askBike: false, currentYear: 2026).get()
        #expect(built.heightCm == 177.8)  // 70 in × 2.54
        #expect(built.weightKg == 72.6)   // 160 lb × 0.4536, to 0.1 kg
        #expect(built.inseamCm == .value(81.28))
        #expect(built.bike == nil)
    }

    @Test func notSureIsRecordedAsUnknownNotAGuess() throws {
        var draft = metricDraft()
        draft.restingHeartRate = ""
        draft.restingHeartRateUnknown = true
        draft.inseamUnknown = true
        draft.crankLength = nil
        draft.crankUnknown = true
        let built = try draft.build(askBike: true, currentYear: 2026).get()
        #expect(built.restingHeartRate == .notSure)
        #expect(built.inseamCm == .notSure)
        #expect(built.bike?.crankLengthMm == .notSure)
    }

    @Test func everyQuestionNeedsAnAnswer() {
        let empty = MeasurementDraft(imperial: false, weightInPounds: false)
        guard case .failure(let errors) = empty.build(askBike: true, currentYear: 2026) else {
            Issue.record("An empty form should not build"); return
        }
        #expect(Set(errors.fields.keys) == ["height", "weight", "birthYear", "restingHeartRate", "inseam", "bikeType", "crank"])
    }

    @Test func implausibleValuesAreRejected() {
        for (field, change) in [
            ("height", { (d: inout MeasurementDraft) in d.heightCm = "17.8" }),      // metres typed into cm
            ("weight", { (d: inout MeasurementDraft) in d.weight = "725" }),
            ("birthYear", { (d: inout MeasurementDraft) in d.birthYear = "2020" }),  // under 13
            ("restingHeartRate", { (d: inout MeasurementDraft) in d.restingHeartRate = "200" }),
        ] {
            var draft = metricDraft()
            change(&draft)
            guard case .failure(let errors) = draft.build(askBike: true, currentYear: 2026) else {
                Issue.record("\(field) should be rejected"); continue
            }
            #expect(errors.fields.keys.contains(field))
        }
    }

    @Test func bikeQuestionsOnlyWhenAsked() throws {
        var draft = metricDraft()
        draft.bikeType = nil
        draft.crankLength = nil
        #expect((try? draft.build(askBike: false, currentYear: 2026).get()) != nil)
    }

    @Test func savedValuesRoundTripIntoTheForm() throws {
        let saved = try metricDraft().build(askBike: true, currentYear: 2026).get()
        let reopened = MeasurementDraft(saved, imperial: false, weightInPounds: false)
        #expect(try reopened.build(askBike: true, currentYear: 2026, now: saved.updatedAt).get() == saved)
    }
}

@MainActor
struct MeasurementStoreTests {
    private func temporaryStore() -> (MeasurementStore, URL) {
        let folder = FileManager.default.temporaryDirectory.appending(path: "measurements-\(UUID().uuidString)")
        return (MeasurementStore(directory: folder), folder)
    }

    private let sample = BodyMeasurements(heightCm: 178, weightKg: 72.5, birthYear: 2004, restingHeartRate: .notSure,
                                          inseamCm: .value(84), bike: nil, updatedAt: Date(timeIntervalSince1970: 1_800_000_000))

    @Test func eachAccountHasItsOwnFile() throws {
        let (store, folder) = temporaryStore()
        defer { try? FileManager.default.removeItem(at: folder) }
        store.load(accountEmail: "alice@example.com")
        try store.save(sample)

        store.load(accountEmail: "bob@example.com")
        #expect(store.current == nil)

        store.load(accountEmail: "ALICE@example.com")
        #expect(store.current == sample)
    }

    @Test func fileNameRevealsNothingAndIsExcludedFromBackup() throws {
        let (store, folder) = temporaryStore()
        defer { try? FileManager.default.removeItem(at: folder) }
        store.load(accountEmail: "alice@example.com")
        try store.save(sample)
        let name = MeasurementStore.fileName(for: "alice@example.com")
        #expect(!name.contains("alice"))
        let values = try folder.appending(path: name).resourceValues(forKeys: [.isExcludedFromBackupKey])
        #expect(values.isExcludedFromBackup == true)
    }

    @Test func deleteRemovesTheFile() throws {
        let (store, folder) = temporaryStore()
        defer { try? FileManager.default.removeItem(at: folder) }
        store.load(accountEmail: "alice@example.com")
        try store.save(sample)
        try store.delete()
        #expect(store.current == nil)
        #expect(!FileManager.default.fileExists(atPath: folder.appending(path: MeasurementStore.fileName(for: "alice@example.com")).path))
    }
}
