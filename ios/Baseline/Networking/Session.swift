import Foundation
import Observation

/// The signed-in state of the app. Every screen reads from this one object, and
/// it is the only place that talks to the API about the account.
@MainActor
@Observable
final class Session {
    enum Phase: Equatable {
        case launching
        /// A saved token exists, but the server couldn't be reached to check it.
        case unreachable(String)
        case signedOut
        case signedIn
    }

    private(set) var phase: Phase = .launching
    private(set) var account: Account?
    /// Bumped whenever training data changes, so screens showing it reload.
    private(set) var dataVersion = 0

    private(set) var api: APIClient
    private let tokenStore: TokenStore

    init(api: APIClient, tokenStore: TokenStore) {
        self.api = api
        self.tokenStore = tokenStore
    }

    /// On launch, resume with the saved token if the server still accepts it.
    func start() async {
        guard let token = tokenStore.load() else {
            phase = .signedOut
            return
        }
        api.token = token
        phase = .launching
        do {
            account = try await api.get("/api/account/")
            phase = .signedIn
        } catch APIError.unauthorized {
            endSession()
        } catch {
            phase = .unreachable((error as? APIError)?.errorDescription ?? APIError.unreachable.errorDescription!)
        }
    }

    func signUp(email: String, password: String) async throws {
        begin(try await api.send("POST", "/api/auth/signup/", body: ["email": email, "password": password]))
    }

    func logIn(email: String, password: String) async throws {
        begin(try await api.send("POST", "/api/auth/login/", body: ["email": email, "password": password]))
    }

    /// Revokes this device's token on the server, then forgets it locally even if the server is unreachable.
    func logOut() async {
        try? await api.sendWithoutResponse("POST", "/api/auth/logout/")
        endSession()
    }

    /// Returns the server's neutral message, which doesn't reveal whether the account exists.
    func requestPasswordReset(email: String) async throws -> String {
        let response: [String: String] = try await api.send("POST", "/api/auth/password-reset/", body: ["email": email])
        return response["detail"] ?? ""
    }

    func updateProfile(_ changes: ProfileChanges) async throws {
        let profile: Profile = try await authorized { try await api.send("PATCH", "/api/profile/", body: changes) }
        account?.profile = profile
    }

    /// Sets or clears the threshold heart rate. Always sends the field (null clears it).
    func setThresholdHeartRate(_ bpm: Int?) async throws {
        struct Change: Encodable {
            let thresholdHr: Int?
            enum CodingKeys: String, CodingKey { case thresholdHr }
            func encode(to encoder: Encoder) throws {
                var container = encoder.container(keyedBy: CodingKeys.self)
                try container.encode(thresholdHr, forKey: .thresholdHr)
            }
        }
        let profile: Profile = try await authorized { try await api.send("PATCH", "/api/profile/", body: Change(thresholdHr: bpm)) }
        account?.profile = profile
        trainingDataChanged()
    }

    func exportData() async throws -> Data {
        try await authorized { try await api.data("/api/account/export/") }
    }

    func deleteAccount(password: String) async throws {
        try await authorized { try await api.sendWithoutResponse("DELETE", "/api/account/", body: ["password": password]) }
        endSession()
    }

    private func begin(_ signedIn: SignedIn) {
        tokenStore.save(signedIn.token)
        api.token = signedIn.token
        account = signedIn.account
        phase = .signedIn
    }

    private func endSession() {
        tokenStore.clear()
        api.token = nil
        account = nil
        phase = .signedOut
    }

    func trainingDataChanged() {
        dataVersion += 1
    }

    /// If the server says the token is no longer valid (expired, revoked by a password
    /// reset), return to the welcome screen instead of leaving the person stuck.
    func authorized<T>(_ operation: () async throws -> T) async throws -> T {
        do {
            return try await operation()
        } catch APIError.unauthorized {
            endSession()
            throw APIError.unauthorized
        }
    }
}
