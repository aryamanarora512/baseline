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

/// Training zones: settings, zones, and ride markers showing how each setting is moving.
extension Session {
    func thresholds() async throws -> ThresholdOverview {
        try await authorized { try await api.get("/api/thresholds/") }
    }

    func thresholdTrends(_ metric: ThresholdMetric, range: String, heartRate: Int?) async throws -> ThresholdTrends {
        var query = ["range": range]
        if let heartRate { query["hr"] = String(heartRate) }
        return try await authorized { try await api.get("/api/thresholds/\(metric.rawValue)/", query: query) }
    }
}

/// The training page's visual analytics.
extension Session {
    func trainingCalendar() async throws -> TrainingCalendar {
        try await authorized { try await api.get("/api/training/calendar/") }
    }

    func powerCurve(range: String, compare: String) async throws -> PowerCurve {
        try await authorized { try await api.get("/api/cycling/power-curve/", query: ["range": range, "compare": compare]) }
    }

    func runningExplorer(range: String) async throws -> RunningExplorer {
        try await authorized { try await api.get("/api/running/explorer/", query: ["range": range]) }
    }

    func triathlonBalance(range: String) async throws -> TriathlonBalance {
        try await authorized { try await api.get("/api/triathlon/balance/", query: ["range": range]) }
    }

    func compareBlocks(a: ClosedRange<Date>, b: ClosedRange<Date>) async throws -> BlockComparison {
        let query = ["a_start": DateText.string(from: a.lowerBound), "a_end": DateText.string(from: a.upperBound),
                     "b_start": DateText.string(from: b.lowerBound), "b_end": DateText.string(from: b.upperBound)]
        return try await authorized { try await api.get("/api/blocks/compare/", query: query) }
    }
}

/// The weekly schedule, the next session, the overview, and the cycling power trend.
extension Session {
    func weeklySchedule() async throws -> WeeklySchedule {
        try await authorized { try await api.get("/api/schedule/week/") }
    }

    func saveWeeklySchedule(_ input: WeeklyScheduleInput) async throws -> WeeklySchedule {
        let saved: WeeklySchedule = try await authorized { try await api.send("PUT", "/api/schedule/week/", body: input) }
        trainingDataChanged()
        return saved
    }

    func nextSession() async throws -> NextSessionState {
        try await authorized { try await api.get("/api/next-session/") }
    }

    func overview(sport: String) async throws -> SportOverview {
        try await authorized { try await api.get("/api/overview/\(sport)/") }
    }

    func powerTrend(range: String) async throws -> PowerTrend {
        try await authorized { try await api.get("/api/cycling/power-trend/", query: ["range": range]) }
    }
}

/// Goals and availability, the training plan, and Today.
extension Session {
    func trainingSetup() async throws -> TrainingSetupState {
        try await authorized { try await api.get("/api/training-setup/") }
    }

    func saveTrainingSetup(_ input: TrainingSetupInput) async throws {
        let _: TrainingSetupState = try await authorized { try await api.send("PUT", "/api/training-setup/", body: input) }
    }

    /// What a plan would look like. Saves nothing.
    func planProposal() async throws -> PlanProposal {
        try await authorized { try await api.get("/api/plan/proposal/") }
    }

    func startPlan() async throws {
        let _: PlanWeekState = try await authorized { try await api.send("POST", "/api/plan/", body: EmptyBody()) }
        trainingDataChanged()
    }

    func planWeek(start: String?) async throws -> PlanWeekState {
        try await authorized { try await api.get("/api/plan/", query: start.map { ["start": $0] } ?? [:]) }
    }

    /// With `announce` off, the caller tells other screens itself once its own feedback has
    /// played, such as the tick after "Mark done".
    func setPlanSession(id: Int, status: String, announce: Bool = true) async throws -> PlanSession {
        let updated: PlanSession = try await authorized {
            try await api.send("POST", "/api/plan/sessions/\(id)/status/", body: PlanSessionStatus(status: status))
        }
        if announce { trainingDataChanged() }
        return updated
    }

    func today() async throws -> TodayState {
        try await authorized { try await api.get("/api/today/") }
    }

    func goalProgress() async throws -> GoalProgressState {
        try await authorized { try await api.get("/api/progress/goals/") }
    }
}

/// The coach. Sending a message can propose a change, but only approving one changes the plan.
extension Session {
    func coachStatus() async throws -> CoachStatus {
        try await authorized { try await api.get("/api/coach/") }
    }

    func sendToCoach(_ text: String, context: String? = nil, history: [ConversationTurn] = []) async throws -> CoachReply {
        let message = CoachMessage(text: text, context: context, history: Array(history.suffix(ConversationTurn.limit)))
        return try await authorized { try await api.send("POST", "/api/coach/message/", body: message, timeout: 60) }
    }

    func proposeMove(sessionID: Int, to date: String) async throws -> CoachReply {
        try await authorized { try await api.send("POST", "/api/coach/move/", body: CoachMove(sessionId: sessionID, date: date)) }
    }

    func approveProposal(id: Int) async throws -> CoachProposal {
        let result: CoachProposal = try await authorized { try await api.send("POST", "/api/coach/proposals/\(id)/approve/", body: CoachEmptyBody()) }
        trainingDataChanged()
        return result
    }

    func declineProposal(id: Int) async throws {
        let _: CoachProposal = try await authorized { try await api.send("POST", "/api/coach/proposals/\(id)/decline/", body: CoachEmptyBody()) }
    }

    func undoProposal(id: Int) async throws -> CoachProposal {
        let result: CoachProposal = try await authorized { try await api.send("POST", "/api/coach/proposals/\(id)/undo/", body: CoachEmptyBody()) }
        trainingDataChanged()
        return result
    }
}

private struct PlanSessionStatus: Encodable, Sendable {
    var status: String
}

private struct EmptyBody: Encodable, Sendable {}
