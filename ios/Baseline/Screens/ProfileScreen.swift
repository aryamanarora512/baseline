import SwiftUI
import UniformTypeIdentifiers

struct ProfileScreen: View {
    @Environment(Session.self) private var session
    @Environment(MeasurementStore.self) private var measurements
    @State private var editing: EditDestination?
    @State private var export: ExportFile?
    @State private var exportProblem: String?
    @State private var exporting = false
    @State private var confirmingDelete = false
    @State private var buildingPlan = false

    enum EditDestination: Hashable { case profile, sports, measurements, sources }

    var body: some View {
        if let account = session.account {
            let profile = account.profile
            Page(title: "Profile") {
                ProfileSection(title: "Account") {
                    DetailRow(label: "Email", value: account.email)
                    DetailRow(label: "Member since", value: account.dateJoined.formatted(
                        Date.FormatStyle(date: .long, time: .omitted, timeZone: TimeZone(identifier: profile.timeZone) ?? .gmt)
                    ))
                }

                ProfileSection(title: "Profile") {
                    DetailRow(label: "Name", value: profile.displayName)
                    DetailRow(label: "Time zone", value: profile.timeZone.replacingOccurrences(of: "_", with: " "))
                    DetailRow(label: "Units", value: "\(profile.distanceUnit == .km ? "Kilometres" : "Miles"), \(profile.weightUnit == .kg ? "kilograms" : "pounds")")
                    DetailRow(label: "Swim distance", value: profile.swimUnit == .yd ? "Yards" : "Metres")
                    DetailRow(label: "Weeks start on", value: profile.weekStart == .monday ? "Monday" : "Sunday")
                    if !profile.goal.isEmpty { DetailRow(label: "Goal", value: profile.goal) }
                    NavigationLink("Edit profile", value: EditDestination.profile).buttonStyle(.secondary)
                }

                ProfileSection(title: "Sports") {
                    DetailRow(label: "Shown", value: profile.views.map(\.label).joined(separator: ", "))
                    if profile.powerliftingEmphasis && profile.views.contains(.strength) {
                        DetailRow(label: "Strength", value: "Powerlifting emphasis")
                    }
                    NavigationLink("Change sports", value: EditDestination.sports).buttonStyle(.secondary)
                }

                ProfileSection(title: "Your plan") {
                    Button("Change goals or days") { buildingPlan = true }.buttonStyle(.secondary)
                }

                ProfileSection(title: "Coach") {
                    CoachDetails()
                }
                .scrollBlur(.uniform)  // the switch is a system control, which the blur's shader can't draw

                ProfileSection(title: "Training zones") {
                    TrainingZonesCard()
                }

                ProfileSection(title: "Measurements") {
                    if let saved = measurements.current {
                        MeasurementRows(saved: saved, profile: profile)
                    }
                    Text("Stored only on this \(ThisDevice.name). Never sent to Baseline's servers or shared.")
                        .font(Typeface.callout).foregroundStyle(.inkMuted)
                    NavigationLink("Edit measurements", value: EditDestination.measurements).buttonStyle(.secondary)
                }

                ProfileSection(title: "Connections") {
                    DetailRow(label: "Garmin", value: "Automatic sync unavailable")
                    DetailRow(label: "Wahoo", value: "Automatic sync unavailable")
                    NavigationLink("Ways to add training", value: EditDestination.sources).buttonStyle(.secondary)
                }

                ProfileSection(title: "Your data") {
                    Text("Download everything Baseline stores about your account as a JSON file.")
                        .font(Typeface.callout).foregroundStyle(.inkMuted)
                    FormAlert(message: exportProblem)
                    Button(exporting ? "Preparing…" : "Export my data") { Task { await prepareExport() } }
                        .buttonStyle(.secondary)
                        .disabled(exporting)
                }

                VStack(spacing: Spacing.m) {
                    Button("Log out") { Task { await session.logOut() } }.buttonStyle(.secondary)
                    Button("Delete account…") { confirmingDelete = true }.buttonStyle(.destructive)
                }
            }
            .navigationDestination(for: PlanRoute.self) { _ in TrainingZonesView() }
            .navigationDestination(for: EditDestination.self) { destination in
                switch destination {
                case .profile:
                    EditPage(title: "Edit profile") { done in
                        ProfileFormView(profile: profile, submitLabel: "Save", onSaved: done)
                    }
                case .sports:
                    EditPage(title: "Sports") { done in
                        SportPickerView(profile: profile, submitLabel: "Save", onSaved: done)
                    }
                case .measurements:
                    EditPage(title: "Measurements") { done in
                        MeasurementsForm(submitLabel: "Save", onSaved: done)
                        DeleteMeasurementsButton()
                    }
                case .sources:
                    Page { DataSourcesView() }
                        .navigationTitle("Add training")
                        .navigationBarTitleDisplayMode(.inline)
                }
            }
            .fileExporter(isPresented: Binding(get: { export != nil }, set: { if !$0 { export = nil } }),
                          document: export, contentType: .json, defaultFilename: "baseline-export") { _ in }
            .sheet(isPresented: $confirmingDelete) { DeleteAccountSheet() }
            .fullScreenCover(isPresented: $buildingPlan) { PlanSetupFlow { buildingPlan = false } }
        }
    }

    /// The server's export plus the measurements kept only on this iPhone, so the
    /// athlete's own copy is complete. The measurements never go to the server.
    private func withDeviceMeasurements(_ serverExport: Data) -> Data {
        guard var json = (try? JSONSerialization.jsonObject(with: serverExport)) as? [String: Any],
              let local = measurements.exportObject() else { return serverExport }
        json["device_only_measurements"] = [
            "note": "Stored only on this \(ThisDevice.name); never sent to Baseline's servers.",
            "measurements": local,
        ]
        return (try? JSONSerialization.data(withJSONObject: json, options: [.prettyPrinted, .sortedKeys])) ?? serverExport
    }

    private func prepareExport() async {
        exporting = true
        exportProblem = nil
        do {
            export = ExportFile(data: withDeviceMeasurements(try await session.exportData()))
        } catch {
            exportProblem = (error as? APIError ?? .unreachable).errorDescription
        }
        exporting = false
    }
}

/// What runs the coach, and where your words go.
private struct CoachDetails: View {
    @Environment(Session.self) private var session
    @AppStorage("coach.speaksReplies") private var speaksReplies = false
    @State private var status: CoachStatus?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            if let status {
                DetailRow(label: "Runs on", value: status.modelAvailable ? status.provider.replacingOccurrences(of: "ollama:", with: "") : "Baseline's rules")
            }
            Toggle("Speak replies", isOn: $speaksReplies).font(Typeface.body)
            Text("Your voice is turned into text on this \(ThisDevice.name) and never sent or kept. \(ThisDevice.whereWordsGo) "
                 + "Nothing goes to an outside AI service, and conversations aren't saved.")
                .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        }
        .task { status = try? await session.coachStatus() }
    }
}

private struct ProfileSection<Content: View>: View {
    let title: String
    @ViewBuilder let content: () -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Eyebrow(title)
            content()
        }
        .padding(.bottom, Spacing.l)
        .overlay(alignment: .bottom) { Rule() }
    }
}

private struct DetailRow: View {
    let label: String
    let value: String

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline) {
                Text(label).foregroundStyle(.inkMuted)
                Spacer(minLength: Spacing.l)
                Text(value).multilineTextAlignment(.trailing)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(label).foregroundStyle(.inkMuted)
                Text(value)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// A pushed editing screen that returns to Profile after a successful save.
private struct EditPage<Content: View>: View {
    @Environment(\.dismiss) private var dismiss
    let title: String
    @ViewBuilder let content: (_ done: @escaping () -> Void) -> Content

    var body: some View {
        Page { content { dismiss() } }
            .scrollDismissesKeyboard(.interactively)
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
    }
}

private struct DeleteAccountSheet: View {
    @Environment(Session.self) private var session
    @Environment(MeasurementStore.self) private var measurements
    @Environment(\.dismiss) private var dismiss
    @State private var password = ""
    @State private var problem: APIError?
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Page {
                Text("This permanently deletes your account, profile, and everything you've added. It can't be undone. Export your data first if you want a copy.")
                    .fixedSize(horizontal: false, vertical: true)
                FormAlert(message: problem?.errorDescription)
                LabeledField(label: "Password", hint: "Enter your password to confirm.",
                             errors: problem?.errors(for: "password") ?? []) {
                    SecureField("", text: $password).textContentType(.password)
                }
                Button(busy ? "Deleting…" : "Delete my account") { Task { await delete() } }
                    .buttonStyle(.destructive)
                    .disabled(busy || password.isEmpty)
            }
            .navigationTitle("Delete account")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            }
        }
    }

    private func delete() async {
        busy = true
        problem = nil
        do {
            let email = session.account?.email
            try await session.deleteAccount(password: password)
            if let email { try? measurements.delete(accountEmail: email) }
        } catch {
            problem = error as? APIError ?? .unreachable
            busy = false
        }
    }
}

/// The export JSON, handed to the system "Save to Files" sheet.
struct ExportFile: FileDocument {
    static let readableContentTypes: [UTType] = [.json]
    let data: Data

    init(data: Data) { self.data = data }

    init(configuration: ReadConfiguration) throws {
        data = configuration.file.regularFileContents ?? Data()
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: data)
    }
}

/// The saved measurements, shown in the athlete's units.
private struct MeasurementRows: View {
    let saved: BodyMeasurements
    let profile: Profile

    private var imperial: Bool { profile.distanceUnit == .mi }

    var body: some View {
        DetailRow(label: "Height", value: length(saved.heightCm, wholeFeet: true))
        DetailRow(label: "Weight", value: profile.weightUnit == .lb
            ? "\(MeasurementDraft.text(saved.weightKg / MeasurementDraft.kgPerPound)) lb"
            : "\(MeasurementDraft.text(saved.weightKg)) kg")
        DetailRow(label: "Born", value: String(saved.birthYear))
        DetailRow(label: "Resting heart rate", value: saved.restingHeartRate.known.map { "\($0) bpm" } ?? "Not sure")
        DetailRow(label: "Inseam", value: saved.inseamCm.known.map { length($0, wholeFeet: false) } ?? "Not sure")
        if let bike = saved.bike {
            DetailRow(label: "Bike", value: bike.type.label)
            DetailRow(label: "Crank length", value: bike.crankLengthMm.known.map { "\(MeasurementDraft.text($0)) mm" } ?? "Not sure")
        }
    }

    private func length(_ cm: Double, wholeFeet: Bool) -> String {
        guard imperial else { return "\(MeasurementDraft.text(cm)) cm" }
        let inches = cm / MeasurementDraft.cmPerInch
        if wholeFeet {
            let rounded = inches.rounded()
            return "\(Int(rounded) / 12) ft \(Int(rounded) % 12) in"
        }
        return "\(MeasurementDraft.text(inches)) in"
    }
}

/// Removes the measurements from this iPhone. The app then asks for them again.
private struct DeleteMeasurementsButton: View {
    @Environment(MeasurementStore.self) private var measurements
    @State private var confirming = false

    var body: some View {
        Button("Delete measurements from this \(ThisDevice.name)…") { confirming = true }
            .buttonStyle(.destructive)
            .confirmationDialog("Delete your measurements?", isPresented: $confirming, titleVisibility: .visible) {
                Button("Delete", role: .destructive) { try? measurements.delete() }
            } message: {
                Text("They're removed from this \(ThisDevice.name). Baseline will ask for them again before you continue.")
            }
    }
}
