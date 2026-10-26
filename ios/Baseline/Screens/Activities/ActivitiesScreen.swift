import SwiftUI

struct ActivitiesScreen: View {
    @Environment(Session.self) private var session
    @State private var sport: String?
    @State private var list: ActivityList?
    @State private var problem: String?

    private static let filters: [(String?, String)] = [
        (nil, "All"), ("cycling", "Rides"), ("running", "Runs"), ("swimming", "Swims"), ("strength", "Lifts"),
    ]

    var body: some View {
        Page(title: "Activities") {
            HStack {
                Text("Everything you've imported or logged, newest first.").foregroundStyle(.inkMuted)
                Spacer(minLength: Spacing.s)
            }
            AddTrainingButton(style: .secondary)
            FlowLayout {
                ForEach(Self.filters, id: \.1) { key, label in
                    Chip(title: label, selected: sport == key) { sport = key }
                }
            }
            if let list {
                if list.results.isEmpty {
                    EmptyStateCard(
                        title: sport == nil ? "Nothing here yet" : "None of these yet",
                        message: "Imported and logged sessions appear here with where they came from, so you can check, edit, or delete any of them."
                    ) { EmptyView() }
                } else {
                    VStack(alignment: .leading, spacing: 0) {
                        Rule()
                        ForEach(list.results) { activity in
                            NavigationLink(value: activity.id) { ActivityRow(activity: activity) }
                                .buttonStyle(.plain)
                                .overlay(alignment: .bottom) { Rule() }
                        }
                    }
                    if list.count > list.results.count {
                        Text("Showing the latest \(list.results.count) of \(list.count).").font(Typeface.caption).foregroundStyle(.inkMuted)
                    }
                }
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 160)
            }
        }
        .navigationDestination(for: Int.self) { ActivityDetailView(activityID: $0) }
        .navigationDestination(for: ExerciseRoute.self) { ExerciseProgressView(key: $0.key) }
        .task(id: "\(sport ?? "all")-\(session.dataVersion)") {
            do {
                list = try await session.activities(sport: sport)
                problem = nil
            } catch {
                problem = (error as? APIError ?? .unreachable).errorDescription
            }
        }
    }
}

struct ActivityRow: View {
    let activity: Activity

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            Group {
                if let sport = activity.sportView {
                    SportIcon(sport: sport, size: 30)
                } else {
                    Image(systemName: "arrow.left.arrow.right").frame(width: 30, height: 30).accessibilityHidden(true)
                }
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(activity.name)
                Text(subtitle).font(Typeface.caption).foregroundStyle(.inkMuted)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(activity.strength.map { "\($0.setCount) set\($0.setCount == 1 ? "" : "s")" }
                     ?? activity.display.distance ?? activity.display.timer ?? "—").monospacedDigit()
                Text(activity.isManual ? "Manual" : "FIT").font(Typeface.caption).foregroundStyle(.inkMuted)
            }
        }
        .padding(.vertical, Spacing.m)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }

    private var subtitle: String {
        var parts = [activity.localDate]
        if let strength = activity.strength {
            parts.append(strength.exercises.map(\.name).joined(separator: ", "))
        }
        if activity.sport == "transition" { parts.append("not counted as training") }
        if activity.environment == "indoor" { parts.append(activity.isVirtual ? "indoor, virtual" : "indoor") }
        if let pool = activity.display.pool { parts.append(pool) }
        if activity.environment == "open_water" { parts.append("open water") }
        return parts.joined(separator: " · ")
    }
}

struct ActivityDetailView: View {
    @Environment(Session.self) private var session
    @Environment(\.dismiss) private var dismiss
    let activityID: Int

    @State private var activity: Activity?
    @State private var problem: String?
    @State private var editing = false
    @State private var confirmingDelete = false
    @State private var deleted = false

    var body: some View {
        Page {
            if let activity {
                header(activity)
                if let strength = activity.strength {
                    StrengthSetsList(detail: strength)
                } else {
                    measurements(activity)
                }
                ForEach(activity.qualityNotes, id: \.self) { note in
                    Text(note).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                }
                if activity.analysable {
                    RideAnalysisSection(activityID: activity.id)
                }
                if activity.multisportGroup != nil {
                    Text("Part of a multisport file. Each leg is counted once; transitions aren't counted as training.")
                        .font(Typeface.callout).foregroundStyle(.inkMuted)
                }
                if !activity.notes.isEmpty {
                    VStack(alignment: .leading, spacing: Spacing.s) {
                        Eyebrow("Notes")
                        Text(activity.notes)
                    }
                }
                provenance(activity)
                FormAlert(message: problem)
                VStack(spacing: Spacing.m) {
                    Button("Edit") { editing = true }.buttonStyle(.secondary)
                    Button("Delete activity…") { confirmingDelete = true }.buttonStyle(.destructive)
                }
            } else if let problem {
                FormAlert(message: problem)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 160)
            }
        }
        .navigationTitle(activity?.name ?? "Activity")
        .navigationBarTitleDisplayMode(.inline)
        .task(id: session.dataVersion) { await load() }
        .sheet(isPresented: $editing) {
            if let activity {
                NavigationStack {
                    if activity.strength != nil {
                        StrengthLogFlow(existing: activity) { editing = false }
                    } else if activity.isManual {
                        ManualActivityForm(existing: activity) { editing = false }
                    } else {
                        MetadataForm(activity: activity) { editing = false }
                    }
                }
            }
        }
        .confirmationDialog("Delete this activity?", isPresented: $confirmingDelete, titleVisibility: .visible) {
            Button("Delete", role: .destructive) { Task { await delete() } }
        } message: {
            Text("It will be removed from your history and from every total. This can't be undone.")
        }
    }

    private func load() async {
        guard !deleted else { return }
        do {
            activity = try await session.activity(id: activityID)
        } catch APIError.rejected {
            problem = "This activity no longer exists."
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    private func delete() async {
        deleted = true
        do {
            try await session.deleteActivity(id: activityID)
            dismiss()
        } catch {
            deleted = false
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    private func header(_ activity: Activity) -> some View {
        HStack(spacing: Spacing.m) {
            if let sport = activity.sportView { SportIcon(sport: sport, size: 44) }
            VStack(alignment: .leading, spacing: 2) {
                Text(activity.name).font(Typeface.title2)
                Text(activity.startedAt.formatted(Date.FormatStyle(date: .complete, time: .shortened)))
                    .font(Typeface.callout).foregroundStyle(.inkMuted)
            }
        }
    }

    private func measurements(_ activity: Activity) -> some View {
        let d = activity.display
        let swim = activity.sport == "swimming"
        // Only measurements that make sense for this sport; anything missing says so.
        var rows: [(String, String?)] = [("Distance", d.distance)]
        if swim {
            rows += [("Session time (with rest)", d.timer),
                     ("Swimming time (no rest)", d.activeSwim),
                     ("Active pace", d.pace.map { pace in d.paceDistance.map { "\(pace) over \($0)" } ?? pace }),
                     ("Pool", activity.environment == "open_water" ? "Open water" : d.pool)]
        } else {
            rows += [("Moving time", d.timer), ("Elapsed time", d.elapsed)]
            if activity.sport != "transition" {
                rows += [("Elevation gain", d.elevation),
                         ("Setting", d.environment + (activity.isVirtual ? " (virtual)" : ""))]
            }
        }
        return VStack(alignment: .leading, spacing: 0) {
            ForEach(rows, id: \.0) { label, value in
                HStack(alignment: .firstTextBaseline) {
                    Text(label).foregroundStyle(.inkMuted)
                    Spacer()
                    Text(value ?? "Not recorded").monospacedDigit().foregroundStyle(value == nil ? Color.inkMuted : Color.ink)
                }
                .padding(.vertical, Spacing.s)
                .overlay(alignment: .bottom) { Rule() }
                .accessibilityElement(children: .combine)
            }
        }
    }

    private func provenance(_ activity: Activity) -> some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            Eyebrow("Source")
            Text(activity.sourceDetail.label)
            if let name = activity.sourceDetail.fileName { Text(name).font(Typeface.callout).foregroundStyle(.inkMuted) }
            if let device = activity.sourceDetail.device, !device.isEmpty {
                Text("Device: \(device)").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
            if let imported = activity.sourceDetail.importedAt {
                Text("Imported \(imported.formatted(date: .abbreviated, time: .shortened))").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
        }
    }
}

/// A weightlifting session's sets, grouped by exercise.
private struct StrengthSetsList: View {
    let detail: StrengthDetail

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            Text(detail.summary).foregroundStyle(.inkMuted)
            ForEach(Array(detail.exercises.enumerated()), id: \.offset) { _, group in
                VStack(alignment: .leading, spacing: 0) {
                    NavigationLink(value: ExerciseRoute(key: group.key)) {
                        HStack {
                            Text(group.name).font(Typeface.headline)
                            Spacer()
                            Text("Progress").font(Typeface.callout).foregroundStyle(.inkMuted)
                            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
                        }
                        .padding(.bottom, Spacing.s)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint("Opens this exercise's progress")
                    Rule()
                    ForEach(Array(group.sets.enumerated()), id: \.offset) { index, set in
                        HStack {
                            Text("Set \(index + 1)").foregroundStyle(.inkMuted)
                            Spacer()
                            Text(set.display).monospacedDigit()
                        }
                        .padding(.vertical, Spacing.s)
                        .overlay(alignment: .bottom) { Rule() }
                        .accessibilityElement(children: .combine)
                    }
                }
            }
        }
    }
}

/// Name, notes, and setting can be corrected on any activity, including imported ones.
struct MetadataForm: View {
    @Environment(Session.self) private var session
    let activity: Activity
    let done: () -> Void

    @State private var name = ""
    @State private var notes = ""
    @State private var environment = ""
    @State private var problem: APIError?
    @State private var busy = false

    var body: some View {
        Page {
            Text("Measurements from an imported file stay as recorded. You can correct how it's labeled.")
                .font(Typeface.callout).foregroundStyle(.inkMuted)
            FormAlert(message: problem?.errorDescription)
            LabeledField(label: "Name", errors: problem?.errors(for: "name") ?? []) {
                TextField("", text: $name)
            }
            if activity.sport != "transition" {
                ChoiceGroup(label: "Setting", selection: $environment, options: EnvironmentOptions.for(activity.sport))
            }
            LabeledField(label: "Notes (optional)", errors: problem?.errors(for: "notes") ?? []) {
                TextField("", text: $notes, axis: .vertical).lineLimit(1...5).padding(.vertical, Spacing.s)
            }
            Button(busy ? "Saving…" : "Save") { Task { await save() } }.buttonStyle(.primary).disabled(busy)
        }
        .navigationTitle("Edit activity")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel", action: done) } }
        .onAppear {
            name = activity.name
            notes = activity.notes
            environment = activity.environment
        }
    }

    private func save() async {
        busy = true
        defer { busy = false }
        do {
            _ = try await session.updateActivity(id: activity.id, ActivityMetadataChange(name: name, notes: notes, environment: environment))
            done()
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }
}

enum EnvironmentOptions {
    static func `for`(_ sport: String) -> [(String, String)] {
        sport == "swimming"
            ? [("pool", "Pool"), ("open_water", "Open water"), ("", "Unknown")]
            : [("outdoor", "Outdoor"), ("indoor", "Indoor"), ("", "Unknown")]
    }
}
