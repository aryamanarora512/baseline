#if targetEnvironment(macCatalyst)
import SwiftUI

/// What the Mac's menu bar adds. The screens are the iPhone's, so anything only a Mac needs is here.
struct MacCommands: Commands {
    let session: Session
    let measurements: MeasurementStore
    @State private var opening = false

    var body: some Commands {
        CommandMenu("Sample Athlete") {
            Button(opening ? "Opening the sample athlete…" : "Open a Year of Sample Training") { Task { await open() } }
                .keyboardShortcut("y", modifiers: [.command, .shift])
                .disabled(opening || session.phase != .signedOut)
            Text(session.phase == .signedOut ? "Invented training, in an account of its own" : "Log out first, in Profile")
        }
        CommandGroup(replacing: .help) {
            Link("Baseline on GitHub", destination: URL(string: "https://github.com/aryamanarora512/baseline")!)
            Button("Show Coach Documents Folder") {
                UIApplication.shared.open(ThisDevice.dataFolder.appending(path: "Coach documents", directoryHint: .isDirectory))
            }
            Button("Open-Source Licences") {
                if let licences = Bundle.main.resourceURL?.appending(path: "Licenses", directoryHint: .isDirectory) { UIApplication.shared.open(licences) }
            }
        }
    }

    private func open() async {
        opening = true
        defer { opening = false }
        try? await session.openSampleAthlete { email in
            measurements.load(accountEmail: email)
            try measurements.save(.sample)
        }
    }
}

extension BodyMeasurements {
    /// The invented athlete's, so the sample opens on their training instead of a form.
    static var sample: BodyMeasurements {
        BodyMeasurements(heightCm: 178, weightKg: 72, birthYear: 1994, restingHeartRate: .value(48), inseamCm: .value(83),
                         bike: BikeSetup(type: .road, crankLengthMm: .value(172.5)), updatedAt: .now)
    }
}

extension View {
    /// The screens are drawn for a phone held upright, so the window keeps that shape: it can
    /// grow taller, and a little wider, but never stretches the layout.
    func phoneShapedWindow() -> some View {
        onAppear {
            for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
                scene.sizeRestrictions?.minimumSize = CGSize(width: 420, height: 720)
                scene.sizeRestrictions?.maximumSize = CGSize(width: 560, height: 1400)
                scene.titlebar?.titleVisibility = .hidden
                scene.titlebar?.toolbar = nil
            }
        }
    }
}
#endif
