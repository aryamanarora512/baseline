import SwiftUI
import UniformTypeIdentifiers

struct ProfileScreen: View {
    @Environment(Session.self) private var session
    @State private var editing: EditDestination?
    @State private var export: ExportFile?
    @State private var exportProblem: String?
    @State private var exporting = false
    @State private var confirmingDelete = false

    enum EditDestination: Hashable { case profile, sports, sources }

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
                case .sources:
                    Page { DataSourcesView() }
                        .navigationTitle("Add training")
                        .navigationBarTitleDisplayMode(.inline)
                }
            }
            .fileExporter(isPresented: Binding(get: { export != nil }, set: { if !$0 { export = nil } }),
                          document: export, contentType: .json, defaultFilename: "baseline-export") { _ in }
            .sheet(isPresented: $confirmingDelete) { DeleteAccountSheet() }
        }
    }

    private func prepareExport() async {
        exporting = true
        exportProblem = nil
        do {
            export = ExportFile(data: try await session.exportData())
        } catch {
            exportProblem = (error as? APIError ?? .unreachable).errorDescription
        }
        exporting = false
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
            try await session.deleteAccount(password: password)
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
