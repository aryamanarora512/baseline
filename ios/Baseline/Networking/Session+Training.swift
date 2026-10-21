import Foundation

/// Activity, import, and progress calls. Each one that changes data bumps
/// dataVersion so the Progress and Activities screens reload.
extension Session {
    func activities(sport: String? = nil) async throws -> ActivityList {
        try await authorized { try await api.get("/api/activities/", query: sport.map { ["sport": $0] } ?? [:]) }
    }

    func activity(id: Int) async throws -> Activity {
        try await authorized { try await api.get("/api/activities/\(id)/") }
    }

    func logActivity(_ input: ManualActivityInput) async throws -> Activity {
        let created: Activity = try await authorized { try await api.send("POST", "/api/activities/", body: input) }
        trainingDataChanged()
        return created
    }

    func replaceActivity(id: Int, with input: ManualActivityInput) async throws -> Activity {
        let updated: Activity = try await authorized { try await api.send("PUT", "/api/activities/\(id)/", body: input) }
        trainingDataChanged()
        return updated
    }

    func updateActivity(id: Int, _ change: ActivityMetadataChange) async throws -> Activity {
        let updated: Activity = try await authorized { try await api.send("PATCH", "/api/activities/\(id)/", body: change) }
        trainingDataChanged()
        return updated
    }

    func deleteActivity(id: Int) async throws {
        try await authorized { try await api.sendWithoutResponse("DELETE", "/api/activities/\(id)/") }
        trainingDataChanged()
    }

    func previewFit(fileName: String, data: Data) async throws -> ImportPreview {
        try await authorized { try await api.upload("/api/imports/fit/preview/", fileName: fileName, data: data) }
    }

    func importFit(fileName: String, data: Data) async throws -> ImportResult {
        let result: ImportResult = try await authorized { try await api.upload("/api/imports/fit/", fileName: fileName, data: data) }
        trainingDataChanged()
        return result
    }

    func progress(_ query: ProgressQuery) async throws -> ProgressSeries {
        try await authorized { try await api.get("/api/progress/", query: query.items) }
    }

    func week(_ query: ProgressQuery, start: String) async throws -> WeekDetail {
        var items = query.items
        items["week"] = start
        return try await authorized { try await api.get("/api/progress/week/", query: items) }
    }
}
