import Foundation
import Testing
@testable import Baseline

/// These pin down the contract between the app and the Django API, using the
/// exact JSON shapes the server sends.
struct APIErrorTests {
    private func body(_ json: String) -> Data { Data(json.utf8) }

    @Test func fieldErrorsKeepServerFieldNames() {
        let error = APIError.from(status: 400, body: body(#"{"email": ["An account with this email already exists."], "password": ["Too short.", "Too common."]}"#))
        #expect(error.errorDescription == "Please check the highlighted fields.")
        #expect(error.errors(for: "email") == ["An account with this email already exists."])
        #expect(error.errors(for: "password") == ["Too short.", "Too common."])
        #expect(error.errors(for: "goal").isEmpty)
    }

    @Test func detailBecomesTheMessage() {
        let error = APIError.from(status: 400, body: body(#"{"detail": "That email and password don't match an account."}"#))
        #expect(error.errorDescription == "That email and password don't match an account.")
    }

    @Test func statusCodesMapToKnownCases() {
        #expect(APIError.from(status: 401, body: Data()) == .unauthorized)
        #expect(APIError.from(status: 429, body: Data()) == .rateLimited)
        #expect(APIError.from(status: 502, body: body("<html>Bad gateway</html>")) == .server)
    }

    @Test func unreadableBodyStillGivesAMessage() {
        let error = APIError.from(status: 400, body: body("not json"))
        #expect(error.errorDescription == "That didn't work. Try again.")
    }
}

struct DecodingTests {
    static let accountJSON = #"""
    {
      "email": "athlete@example.com",
      "date_joined": "2026-10-17T22:54:15.107123Z",
      "profile": {
        "display_name": "", "time_zone": "UTC", "distance_unit": "km", "weight_unit": "kg",
        "swim_unit": "yd", "week_start": "monday",
        "goal": "", "primary_sport": "", "additional_sports": [], "powerlifting_emphasis": false,
        "setup_complete": false, "views": []
      }
    }
    """#

    @Test func decodesServerTimestampsWithMicroseconds() throws {
        let account = try APIClient.decoder.decode(Account.self, from: Data(Self.accountJSON.utf8))
        let expected = Date(timeIntervalSince1970: 1_792_277_655.107)
        #expect(abs(account.dateJoined.timeIntervalSince(expected)) < 0.001)
        #expect(APIClient.parseTimestamp("2026-10-17T22:54:15Z") != nil)
    }

    @Test func newAccountStartsAtTheProfileStep() throws {
        let account = try APIClient.decoder.decode(Account.self, from: Data(Self.accountJSON.utf8))
        #expect(account.profile.primary == nil)
        #expect(account.profile.pendingSetupStep == .profile)
    }

    @Test func setupStepsFollowTheProfile() throws {
        var profile = try APIClient.decoder.decode(Account.self, from: Data(Self.accountJSON.utf8)).profile
        profile.displayName = "Sam"
        #expect(profile.pendingSetupStep == .sports)
        profile.primarySport = "triathlon"
        #expect(profile.pendingSetupStep == .data)
        profile.setupComplete = true
        #expect(profile.pendingSetupStep == nil)
    }

    @Test func profileChangesSendOnlyWhatChanged() throws {
        let data = try APIClient.encoder.encode(ProfileChanges(primarySport: .strength, powerliftingEmphasis: true))
        let json = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(Set(json.keys) == ["primary_sport", "powerlifting_emphasis"])
        #expect(json["primary_sport"] as? String == "strength")
    }
}
