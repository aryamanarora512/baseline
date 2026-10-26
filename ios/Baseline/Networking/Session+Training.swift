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

/// Ride analysis, training zones, the next-workout recommendation, and the schedule.
extension Session {
    func analysis(activityID: Int) async throws -> RideAnalysis {
        try await authorized { try await api.get("/api/activities/\(activityID)/analysis/") }
    }

    func analysableRides() async throws -> ActivityList {
        try await authorized { try await api.get("/api/activities/", query: ["sport": "cycling", "analysis": "1"]) }
    }

    func ftpState() async throws -> FtpState {
        try await authorized { try await api.get("/api/ftp/") }
    }

    func saveFtp(_ input: FtpInput) async throws -> FtpValue {
        let saved: FtpValue = try await authorized { try await api.send("POST", "/api/ftp/", body: input) }
        trainingDataChanged()
        return saved
    }

    func deleteFtp(id: Int) async throws {
        try await authorized { try await api.sendWithoutResponse("DELETE", "/api/ftp/\(id)/") }
        trainingDataChanged()
    }

    func nextWorkout() async throws -> NextWorkoutState {
        try await authorized { try await api.get("/api/next-workout/") }
    }

    func workout(key: String, ftp: Int?) async throws -> Workout {
        try await authorized { try await api.get("/api/workouts/\(key)/", query: ftp.map { ["ftp": String($0)] } ?? [:]) }
    }

    func schedule(_ input: PlanInput) async throws -> ScheduledWorkout {
        let planned: ScheduledWorkout = try await authorized { try await api.send("POST", "/api/schedule/", body: input) }
        trainingDataChanged()
        return planned
    }

    func unschedule(id: Int) async throws {
        try await authorized { try await api.sendWithoutResponse("DELETE", "/api/schedule/\(id)/") }
        trainingDataChanged()
    }

    func dismiss(recommendationID: Int) async throws {
        try await authorized {
            try await api.sendWithoutResponse("POST", "/api/recommendations/\(recommendationID)/response/", body: ["response": "dismissed"])
        }
        trainingDataChanged()
    }
}

/// Weightlifting: the exercise catalog, logging sessions, and progress per exercise.
extension Session {
    func exerciseCatalog() async throws -> ExerciseCatalog {
        try await authorized { try await api.get("/api/strength/exercises/") }
    }

    func logStrength(_ input: StrengthSessionInput) async throws -> Activity {
        let created: Activity = try await authorized { try await api.send("POST", "/api/strength/sessions/", body: input) }
        trainingDataChanged()
        return created
    }

    func replaceStrength(id: Int, with input: StrengthSessionInput) async throws -> Activity {
        let updated: Activity = try await authorized { try await api.send("PUT", "/api/strength/sessions/\(id)/", body: input) }
        trainingDataChanged()
        return updated
    }

    func strengthOverview() async throws -> StrengthOverview {
        try await authorized { try await api.get("/api/strength/progress/") }
    }

    func exerciseProgress(key: String, metric: String?, range: String) async throws -> ExerciseProgress {
        var query = ["range": range]
        if let metric { query["metric"] = metric }
        return try await authorized { try await api.get("/api/strength/progress/\(key)/", query: query) }
    }
}
