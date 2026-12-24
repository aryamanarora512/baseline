import CryptoKit
import Foundation
import Observation

/// Keeps each account's measurements in a file on this device only.
///
/// - Never sent to Baseline's servers: nothing here talks to the network.
/// - Encrypted at rest with iOS Data Protection (`.complete`: unreadable while the
///   phone is locked).
/// - Excluded from iCloud and computer backups, so it doesn't leave the device.
/// - One file per account, named by a hash of the email, so another account
///   signed in on the same phone can't see it and the file name reveals nothing.
@MainActor
@Observable
final class MeasurementStore {
    private(set) var current: BodyMeasurements?
    /// The year of birth from the age given in onboarding, offered when the measurements are
    /// first filled in so nobody is asked twice. Held in memory only; saving the form keeps it.
    var suggestedBirthYear: Int?
    /// The account whose file has been read, so screens can wait for it.
    private(set) var loadedAccount: String?

    private let directory: URL

    init(directory: URL? = nil) {
        self.directory = directory ?? ThisDevice.dataFolder.appending(path: "Measurements", directoryHint: .isDirectory)
    }

    nonisolated static func fileName(for email: String) -> String {
        let digest = SHA256.hash(data: Data(email.lowercased().utf8))
        return digest.map { String(format: "%02x", $0) }.joined() + ".json"
    }

    private func url(for email: String) -> URL {
        directory.appending(path: Self.fileName(for: email))
    }

    func load(accountEmail: String?) {
        guard let accountEmail else {
            current = nil
            loadedAccount = nil
            return
        }
        let file = url(for: accountEmail)
        current = (try? Data(contentsOf: file)).flatMap { try? Self.decoder.decode(BodyMeasurements.self, from: $0) }
        loadedAccount = accountEmail
    }

    func save(_ measurements: BodyMeasurements) throws {
        guard let account = loadedAccount else { return }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try Self.excludeFromBackup(directory)
        let file = url(for: account)
        try Self.encoder.encode(measurements).write(to: file, options: [.atomic, .completeFileProtection])
        try Self.excludeFromBackup(file)
        #if targetEnvironment(macCatalyst)  // a Mac has no Data Protection, so the file's own permissions do the job
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
        #endif
        current = measurements
    }

    /// Removes the signed-in account's measurements from this device.
    func delete() throws {
        guard let account = loadedAccount else { return }
        try delete(accountEmail: account)
    }

    /// Removes an account's measurements, e.g. after the account itself is deleted.
    func delete(accountEmail: String) throws {
        let file = url(for: accountEmail)
        if FileManager.default.fileExists(atPath: file.path) {
            try FileManager.default.removeItem(at: file)
        }
        if accountEmail == loadedAccount { current = nil }
    }

    /// The measurements as JSON, for adding to the athlete's own data export.
    func exportObject() -> Any? {
        guard let current, let data = try? Self.encoder.encode(current) else { return nil }
        return try? JSONSerialization.jsonObject(with: data)
    }

    private static func excludeFromBackup(_ url: URL) throws {
        var url = url
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try url.setResourceValues(values)
    }

    static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.sortedKeys]
        return encoder
    }()

    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }()
}
