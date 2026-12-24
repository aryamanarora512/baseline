import Foundation

/// What Baseline is running on, for the few sentences and paths where it matters. Everything
/// the app says about where data lives has to be true of the device it's on.
enum ThisDevice {
    #if targetEnvironment(macCatalyst)
    static let name = "Mac"
    static let tabBarPadding: CGFloat = 12  // a window has no home indicator to make room for
    /// `~/Library/Application Support/Baseline`: the database, the measurements, and the token.
    static let dataFolder = URL.applicationSupportDirectory.appending(path: "Baseline", directoryHint: .isDirectory)
    static let measurementsKept = "Stored only on this Mac, in a file only your Mac account can read."
    static let backups = "iCloud or Time Machine backups"
    static let whereWordsGo = "Your words stay on this Mac: Baseline's server and its model both run here."
    static let resetIntro = "Enter the email you signed up with. Accounts in the Mac app exist only on this Mac, so the page to choose a new password opens in your browser. No email is sent."
    static let resetAnswer: String? = "If an account on this Mac uses that email, the page to choose a new password has opened in your browser. It works for three hours."
    #else
    static let name = "iPhone"
    static let tabBarPadding: CGFloat = -11  // sits 23 pt above the screen edge, as in the reference
    static let dataFolder = URL.applicationSupportDirectory
    static let measurementsKept = "Stored only on this iPhone and protected by your passcode."
    static let backups = "iCloud backups"
    static let whereWordsGo = "Your words go only to your Baseline server, which runs the model itself."
    static let resetIntro = "Enter the email you signed up with. We'll send a link to choose a new password in your browser."
    static let resetAnswer: String? = nil
    #endif
}
