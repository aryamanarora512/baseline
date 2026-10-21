import SwiftUI

/// Display name, time zone, units, and goal. Used in setup and when editing the profile.
struct ProfileFormView: View {
    @Environment(Session.self) private var session
    let profile: Profile
    /// First-time setup suggests the time zone and units from the device's settings.
    var suggestDefaults = false
    let submitLabel: String
    let onSaved: () -> Void

    @State private var displayName = ""
    @State private var timeZone = "UTC"
    @State private var distanceUnit = DistanceUnit.km
    @State private var weightUnit = WeightUnit.kg
    @State private var swimUnit = SwimUnit.yd
    @State private var weekStart = WeekStart.monday
    @State private var goal = ""
    @State private var problem: APIError?
    @State private var busy = false
    @State private var loaded = false

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            FormAlert(message: problem?.errorDescription)

            LabeledField(label: "Display name", hint: "How Baseline addresses you. It isn't shown to anyone else.",
                         errors: problem?.errors(for: "display_name") ?? []) {
                TextField("", text: $displayName).textContentType(.nickname)
            }

            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Time zone").font(Typeface.label)
                Text("Used to show the dates and times of your sessions.").font(Typeface.callout).foregroundStyle(.inkMuted)
                NavigationLink {
                    TimeZonePicker(selection: $timeZone)
                } label: {
                    HStack {
                        Text(timeZone.replacingOccurrences(of: "_", with: " "))
                        Spacer()
                        Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.inkMuted)
                    }
                    .padding(.horizontal, Spacing.m)
                    .frame(minHeight: Metrics.touch)
                    .background(.surface, in: .rect(cornerRadius: Metrics.radius))
                    .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(.inkFaint, lineWidth: 1))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Time zone, \(timeZone.replacingOccurrences(of: "_", with: " "))")
                ForEach(problem?.errors(for: "time_zone") ?? [], id: \.self) { FieldError(text: $0) }
            }

            ChoiceGroup(label: "Distance", selection: $distanceUnit, options: [(.km, "Kilometres"), (.mi, "Miles")])
            ChoiceGroup(label: "Weight", selection: $weightUnit, options: [(.kg, "Kilograms"), (.lb, "Pounds")])
            ChoiceGroup(label: "Swim distance", selection: $swimUnit, options: [(.yd, "Yards"), (.m, "Metres")])
            ChoiceGroup(label: "Weeks start on", selection: $weekStart, options: [(.monday, "Monday"), (.sunday, "Sunday")])

            LabeledField(label: "Goal (optional)", hint: "A short note for yourself, such as a race or a lift you're working toward.",
                         errors: problem?.errors(for: "goal") ?? []) {
                TextField("", text: $goal)
                    .onChange(of: goal) { _, new in if new.count > 140 { goal = String(new.prefix(140)) } }
            }

            Button(busy ? "Saving…" : submitLabel) { Task { await save() } }
                .buttonStyle(.primary)
                .disabled(busy)
        }
        .onAppear(perform: loadOnce)
    }

    private func loadOnce() {
        guard !loaded else { return }
        loaded = true
        displayName = profile.displayName
        goal = profile.goal
        if suggestDefaults {
            timeZone = TimeZone.current.identifier
            let imperial = Locale.current.measurementSystem == .us
            distanceUnit = imperial ? .mi : .km
            weightUnit = imperial ? .lb : .kg
            swimUnit = imperial ? .yd : .m
            weekStart = profile.weekStart
        } else {
            timeZone = profile.timeZone
            distanceUnit = profile.distanceUnit
            weightUnit = profile.weightUnit
            swimUnit = profile.swimUnit
            weekStart = profile.weekStart
        }
    }

    private func save() async {
        let name = displayName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else {
            problem = .rejected(message: "Please check the highlighted fields.", fields: ["display_name": ["Enter a name to show in Baseline."]])
            return
        }
        busy = true
        problem = nil
        do {
            try await session.updateProfile(ProfileChanges(
                displayName: name, timeZone: timeZone, distanceUnit: distanceUnit, weightUnit: weightUnit,
                swimUnit: swimUnit, weekStart: weekStart, goal: goal
            ))
            onSaved()
        } catch {
            problem = error as? APIError ?? .unreachable
        }
        busy = false
    }
}

/// A searchable list of IANA time zones.
struct TimeZonePicker: View {
    @Binding var selection: String
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""

    private var zones: [String] {
        let all = Set(TimeZone.knownTimeZoneIdentifiers + ["UTC"])
        let readable = { (zone: String) in zone.replacingOccurrences(of: "_", with: " ") }
        return all.filter { query.isEmpty || readable($0).localizedCaseInsensitiveContains(query) }.sorted()
    }

    var body: some View {
        List(zones, id: \.self) { zone in
            Button {
                selection = zone
                dismiss()
            } label: {
                HStack {
                    Text(zone.replacingOccurrences(of: "_", with: " ")).font(Typeface.body)
                    Spacer()
                    if zone == selection {
                        Image(systemName: "checkmark").accessibilityHidden(true)
                    }
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .listRowBackground(Color.surface)
            .accessibilityAddTraits(zone == selection ? .isSelected : [])
        }
        .scrollContentBackground(.hidden)
        .pageBackground()
        .searchable(text: $query, prompt: "Search, e.g. New York")
        .navigationTitle("Time zone")
        .navigationBarTitleDisplayMode(.inline)
    }
}
