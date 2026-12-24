#if targetEnvironment(macCatalyst)
import Darwin
import Foundation

/// Baseline's own server, running privately inside the Mac app (decision 065).
///
/// The iPhone app and this one are the same screens, and both only draw what the Django server
/// works out. On the Mac that server comes along: Python, the planner, the analytics, and the
/// coach are in the app's Resources, and this starts them when the app opens.
///
/// - The app opens the listening socket itself, on 127.0.0.1 and a port the system picks, and
///   hands it over. Other computers can't connect, and nothing can take the port in between.
/// - The server holds the other end of a pipe from this app. When the app quits, or crashes,
///   the pipe closes and the server stops with it.
@MainActor
final class MacServer {
    static let shared = MacServer()

    nonisolated let baseURL: URL
    /// Made for this launch. The server gives the sample athlete only to whoever has it.
    nonisolated let secret = UUID().uuidString
    private var lifeline: Int32 = -1
    private(set) var problem: String?

    private init() {
        let (listener, port) = Self.listen()
        baseURL = URL(string: "http://127.0.0.1:\(port)")!
        if listener < 0 {
            problem = "no port to listen on"
        } else {
            start(listener)
            close(listener)  // the server has its own copy; if it stops, connections should fail
        }
    }

    /// Returns once the server answers. The first launch also makes the database. If it never
    /// answers, the app goes on and shows its ordinary "Can't connect" screen.
    func untilReady() async {
        let health = baseURL.appending(path: "/healthz")
        for _ in 0..<240 {
            var request = URLRequest(url: health)
            request.timeoutInterval = 2
            if let (_, response) = try? await URLSession.shared.data(for: request), (response as? HTTPURLResponse)?.statusCode == 200 { return }
            try? await Task.sleep(for: .milliseconds(150))
        }
    }

    private static func listen() -> (Int32, UInt16) {
        let descriptor = socket(AF_INET, SOCK_STREAM, 0)
        var address = sockaddr_in()
        address.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        address.sin_family = sa_family_t(AF_INET)
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        address.sin_port = 0
        var length = socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound = withUnsafeMutablePointer(to: &address) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { generic in
                bind(descriptor, generic, length) == 0 && Darwin.listen(descriptor, 64) == 0 && getsockname(descriptor, generic, &length) == 0
            }
        }
        guard descriptor >= 0, bound else { return (-1, 9) }
        return (descriptor, UInt16(bigEndian: address.sin_port))
    }

    private func start(_ listener: Int32) {
        guard let server = Bundle.main.resourceURL?.appending(path: "server"),
              FileManager.default.fileExists(atPath: server.path) else {
            problem = "the server isn't in this build"
            return
        }
        let logs = URL.libraryDirectory.appending(path: "Logs/Baseline")
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)

        var pipeEnds: [Int32] = [0, 0]
        guard pipe(&pipeEnds) == 0 else { return }
        lifeline = pipeEnds[1]

        var files: posix_spawn_file_actions_t?
        posix_spawn_file_actions_init(&files)
        defer { posix_spawn_file_actions_destroy(&files) }
        posix_spawn_file_actions_adddup2(&files, pipeEnds[0], 0)
        // Written fresh each launch: what went wrong, if anything did.
        posix_spawn_file_actions_addopen(&files, 1, logs.appending(path: "server.log").path, O_WRONLY | O_CREAT | O_TRUNC, 0o600)
        posix_spawn_file_actions_adddup2(&files, 1, 2)
        posix_spawn_file_actions_adddup2(&files, listener, 3)

        var attributes: posix_spawnattr_t?
        posix_spawnattr_init(&attributes)
        defer { posix_spawnattr_destroy(&attributes) }
        // Only the four files above are passed on, nothing else the app has open.
        posix_spawnattr_setflags(&attributes, Int16(POSIX_SPAWN_CLOEXEC_DEFAULT))

        let program = server.appending(path: "python/bin/baseline-server").path
        // -I: ignore this Mac's own Python settings. -B: never write into the app, which would break its signature.
        let arguments = [program, "-I", "-B", server.appending(path: "run.py").path]
        let environment = [
            "HOME=\(NSHomeDirectory())", "PATH=/usr/bin:/bin", "LANG=en_US.UTF-8", "TMPDIR=\(NSTemporaryDirectory())",
            "BASELINE_DATA_DIR=\(ThisDevice.dataFolder.path)", "BASELINE_DESKTOP_SECRET=\(secret)",
        ]
        var argv = arguments.map { strdup($0) } + [nil]
        var envp = environment.map { strdup($0) } + [nil]
        defer { (argv + envp).forEach { free($0) } }
        var pid = pid_t()
        let result = posix_spawn(&pid, program, &files, &attributes, &argv, &envp)
        close(pipeEnds[0])
        if result != 0 { problem = String(cString: strerror(result)) }
    }
}

/// The sign-in token, in a file only this Mac account can read, beside the database it opens.
/// The Keychain would ask permission again after every update, because the app isn't signed
/// with a paid developer identity, and it would protect nothing that isn't already in that folder.
struct FileTokenStore: TokenStore {
    private var file: URL { ThisDevice.dataFolder.appending(path: "token") }

    func load() -> String? {
        (try? String(contentsOf: file, encoding: .utf8)).flatMap { $0.isEmpty ? nil : $0 }
    }

    func save(_ token: String) {
        try? FileManager.default.createDirectory(at: ThisDevice.dataFolder, withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: file.path, contents: Data(token.utf8), attributes: [.posixPermissions: 0o600])
    }

    func clear() {
        try? FileManager.default.removeItem(at: file)
    }
}
#endif
