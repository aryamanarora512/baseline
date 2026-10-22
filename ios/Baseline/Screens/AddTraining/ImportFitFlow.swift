import SwiftUI
import UniformTypeIdentifiers

/// Choose a .fit file → the server checks and previews it (nothing saved) →
/// review sessions and possible duplicates → import, all or nothing.
struct ImportFitFlow: View {
    @Environment(Session.self) private var session
    let done: () -> Void

    @State private var choosing = true
    @State private var file: (name: String, data: Data)?
    @State private var preview: ImportPreview?
    @State private var result: ImportResult?
    @State private var problem: String?
    @State private var busy = false

    private static let fitType = UTType(filenameExtension: "fit") ?? .data

    var body: some View {
        Page {
            if let result {
                imported(result)
            } else if let preview {
                review(preview)
            } else {
                Text("Choose an activity file you've exported, ending in .fit. If your export is a .zip, unzip it first; the Files app can do this.")
                    .fixedSize(horizontal: false, vertical: true)
                FormAlert(message: problem)
                if busy {
                    ProgressView("Checking the file").frame(maxWidth: .infinity)
                } else {
                    Button("Choose a file") { choosing = true }.buttonStyle(.primary)
                }
            }
        }
        .navigationTitle("Import a FIT file")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .cancellationAction) { Button(result == nil ? "Cancel" : "Done", action: done) } }
        .fileImporter(isPresented: $choosing, allowedContentTypes: [Self.fitType, .data]) { picked in
            Task { await check(picked) }
        }
    }

    private func check(_ picked: Result<URL, Error>) async {
        problem = nil
        guard case .success(let url) = picked else { return }
        let granted = url.startAccessingSecurityScopedResource()
        defer { if granted { url.stopAccessingSecurityScopedResource() } }
        guard let data = try? Data(contentsOf: url) else {
            problem = "That file couldn't be opened. Try saving it to Files first."
            return
        }
        busy = true
        defer { busy = false }
        do {
            preview = try await session.previewFit(fileName: url.lastPathComponent, data: data)
            file = (url.lastPathComponent, data)
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    private func confirm() async {
        guard let file else { return }
        busy = true
        defer { busy = false }
        do {
            result = try await session.importFit(fileName: file.name, data: file.data)
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    @ViewBuilder
    private func review(_ preview: ImportPreview) -> some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Text(preview.fileName).font(Typeface.headline)
            if !preview.device.isEmpty { Text("Recorded on: \(preview.device)").font(Typeface.callout).foregroundStyle(.inkMuted) }
            if preview.multisport {
                Text("Multisport file: each leg becomes its own activity and is counted once. Transitions are kept but not counted as training.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
        }
        if let already = preview.alreadyImported {
            FormAlert(message: "You imported this exact file on \(already.importedAt.formatted(date: .abbreviated, time: .shortened)). Importing it again won't add anything.", tone: .info)
        }
        VStack(alignment: .leading, spacing: 0) {
            Rule()
            ForEach(preview.sessions, id: \.index) { item in
                PreviewRow(item: item).overlay(alignment: .bottom) { Rule() }
            }
        }
        ForEach(preview.skipped, id: \.self) { Text($0).font(Typeface.callout).foregroundStyle(.inkMuted) }
        Text("After importing you can rename an activity or set whether it was indoors or outdoors. Recorded measurements stay as they are in the file.")
            .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
        FormAlert(message: problem)
        if preview.alreadyImported == nil {
            Button(busy ? "Importing…" : (preview.sessions.count == 1 ? "Import activity" : "Import \(preview.sessions.count) activities")) {
                Task { await confirm() }
            }
            .buttonStyle(.primary)
            .disabled(busy)
        }
        Button("Choose a different file") {
            self.preview = nil
            file = nil
            choosing = true
        }
        .buttonStyle(.quiet)
    }

    @ViewBuilder
    private func imported(_ result: ImportResult) -> some View {
        FormAlert(message: result.activities.count == 1 ? "Imported 1 activity." : "Imported \(result.activities.count) activities.", tone: .info)
        VStack(alignment: .leading, spacing: 0) {
            Rule()
            ForEach(result.activities) { ActivityRow(activity: $0).overlay(alignment: .bottom) { Rule() } }
        }
        Text("Find them in Activities and on Progress.").font(Typeface.callout).foregroundStyle(.inkMuted)
        Button("Done", action: done).buttonStyle(.primary)
    }
}

private struct PreviewRow: View {
    let item: PreviewSession

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            HStack(spacing: Spacing.m) {
                if let sport = SportView(rawValue: item.sport) { SportIcon(sport: sport, size: 28) }
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.name)
                    Text("\(item.localDate) at \(item.localTime)").font(Typeface.caption).foregroundStyle(.inkMuted)
                }
            }
            let facts = [item.display.distance, item.display.timer.map { "\($0) moving" }, item.display.pace, item.display.pool]
                .compactMap { $0 }
            if !facts.isEmpty { Text(facts.joined(separator: " · ")).font(Typeface.callout).monospacedDigit() }
            ForEach(item.qualityNotes, id: \.self) { Text($0).font(Typeface.callout).foregroundStyle(.inkMuted) }
            ForEach(item.possibleDuplicates, id: \.id) { dup in
                Text("Possible duplicate: “\(dup.name)” on \(dup.localDate) (\(dup.source.lowercased())). Both will be kept; delete one afterwards if they're the same session.")
                    .font(Typeface.callout).foregroundStyle(.danger).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, Spacing.m)
        .accessibilityElement(children: .combine)
    }
}
