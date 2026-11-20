import Foundation

/// The first conversation. Reading answers saves nothing; `finishOnboarding` saves what the
/// athlete confirmed, through the same calls the setup forms use.
extension Session {
    func onboardingScript() async throws -> OnboardingScript {
        try await authorized { try await api.get("/api/coach/onboarding/") }
    }

    func readOnboardingAnswer(key: String, text: String, days: [Int]) async throws -> OnboardingTypedAnswer {
        let request = OnboardingAnswerRequest(key: key, text: text, days: days.isEmpty ? nil : days)
        return try await authorized { try await api.send("POST", "/api/coach/onboarding/answer/", body: request) }
    }

    /// Reading the open answer can take the model several seconds, more when it's just been woken.
    func interpretOnboarding(_ answers: OnboardingAnswers, text: String, mainGoal: String?,
                             history: [ConversationTurn] = []) async throws -> OnboardingResult {
        let request = OnboardingInterpretRequest(answers: answers, text: text, mainGoal: mainGoal,
                                                 history: Array(history.suffix(ConversationTurn.limit)))
        return try await authorized { try await api.send("POST", "/api/coach/onboarding/interpret/", body: request, timeout: 60) }
    }

    /// Saves the profile and setup the athlete confirmed. The plan itself starts from the
    /// setup flow's review step, and `completeSetup` follows once it has.
    func saveOnboarding(profile draft: OnboardingResult.ProfileDraft, setup: TrainingSetupInput) async throws {
        var changes = ProfileChanges.deviceDefaults()
        changes.displayName = draft.displayName
        changes.primarySport = Sport(rawValue: draft.primarySport)
        changes.additionalSports = draft.additionalSports.compactMap(Sport.init(rawValue:))
        try await updateProfile(changes)
        try await saveTrainingSetup(setup)
    }

    func completeSetup() async throws {
        try await updateProfile(ProfileChanges(setupComplete: true))
    }
}

extension ProfileChanges {
    /// Time zone, units, and the first day of the week from the phone's own settings, the
    /// same defaults the profile form suggests. All of them can be changed in Profile.
    static func deviceDefaults(locale: Locale = .current, calendar: Calendar = .current, timeZone: TimeZone = .current) -> ProfileChanges {
        let imperial = locale.measurementSystem == .us
        return ProfileChanges(timeZone: timeZone.identifier, distanceUnit: imperial ? .mi : .km, weightUnit: imperial ? .lb : .kg,
                              swimUnit: imperial ? .yd : .m, weekStart: calendar.firstWeekday == 1 ? .sunday : .monday)
    }
}
