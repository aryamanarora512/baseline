import SwiftUI

/// Log a ride, run, or swim by hand, or edit one that was logged by hand.
/// Values are entered in the athlete's units; the server stores metres and seconds.
struct ManualActivityForm: View {
    @Environment(Session.self) private var session
    var existing: Activity?
    /// Preselects the sport and hides the choice (when it was picked on the + sheet).
    var initialSport: String?
    let done: () -> Void

    @State private var sport = "cycling"
    @State private var name = ""
    @State private var startedAt = Date()
    @State private var distance = ""
    @State private var distanceUnit = "km"
    @State private var moving = DurationInput()
    @State private var elapsed = DurationInput()
    @State private var elevation = ""
    @State private var environment = ""
    @State private var poolLength = ""
    @State private var poolUnit = "yd"
    @State private var swimming = DurationInput()
    @State private var notes = ""
    @State private var problem: APIError?
    @State private var busy = false
    @State private var loaded = false

    private var profile: Profile? { session.account?.profile }
    private var isSwim: Bool { sport == "swimming" }
    private var elevationUnit: String { profile?.distanceUnit == .mi ? "ft" : "m" }
    private static let titles = ["cycling": "Log a ride", "running": "Log a run", "swimming": "Log a swim"]
    private static let metresPer: [String: Double] = ["km": 1000, "mi": 1609.344, "m": 1, "yd": 0.9144, "ft": 0.3048]

    var body: some View {
        Page {
            FormAlert(message: problem?.errorDescription)
            if existing == nil && initialSport == nil {
                ChoiceGroup(label: "Sport", selection: $sport, options: [("cycling", "Ride"), ("running", "Run"), ("swimming", "Swim")])
                    .onChange(of: sport) { _, _ in applyUnitDefaults() }
            }
            DatePicker("Started", selection: $startedAt, in: ...Date())
                .font(Typeface.label)
                .accessibilityHint("Date and time in your time zone")
            LabeledField(label: "Name (optional)", errors: errors("name")) { TextField("", text: $name) }

            HStack(alignment: .bottom, spacing: Spacing.m) {
                LabeledField(label: isSwim ? "Distance" : "Distance (optional)", errors: errors("distance")) {
                    TextField("", text: $distance).keyboardType(.decimalPad)
                }
                ChoiceGroup(label: "Unit", selection: $distanceUnit,
                            options: isSwim ? [("yd", "yd"), ("m", "m")] : [("km", "km"), ("mi", "mi")])
            }

            if isSwim {
                ChoiceGroup(label: "Where", selection: $environment, options: EnvironmentOptions.for(sport))
                if environment == "pool" {
                    HStack(alignment: .bottom, spacing: Spacing.m) {
                        LabeledField(label: "Pool length", errors: errors("pool_length")) {
                            TextField("", text: $poolLength).keyboardType(.decimalPad)
                        }
                        ChoiceGroup(label: "Unit", selection: $poolUnit, options: [("yd", "yd"), ("m", "m")])
                    }
                }
                DurationField(label: "Session time (optional)", hint: "From start to finish, including rest.",
                              value: $moving, errors: errors("timer_seconds"))
                DurationField(label: "Swimming time (optional)",
                              hint: "Time actually swimming, excluding rest. Needed for active pace.",
                              value: $swimming, errors: errors("active_swim_seconds"))
            } else {
                DurationField(label: "Moving time", hint: "Excluding stops.", value: $moving, errors: errors("timer_seconds"))
                DurationField(label: "Elapsed time (optional)", hint: "Start to finish, including stops.",
                              value: $elapsed, errors: errors("elapsed_seconds"))
                LabeledField(label: "Elevation gain (\(elevationUnit), optional)", errors: errors("elevation_gain")) {
                    TextField("", text: $elevation).keyboardType(.numberPad)
                }
                ChoiceGroup(label: "Setting", selection: $environment, options: EnvironmentOptions.for(sport))
            }
            LabeledField(label: "Notes (optional)", errors: errors("notes")) {
                TextField("", text: $notes, axis: .vertical).lineLimit(1...5).padding(.vertical, Spacing.s)
            }
            Button(busy ? "Saving…" : "Save") { Task { await save() } }.buttonStyle(.primary).disabled(busy)
        }
        .scrollDismissesKeyboard(.interactively)
        .navigationTitle(existing != nil ? "Edit activity" : Self.titles[initialSport ?? ""] ?? "Log an activity")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel", action: done) } }
        .onAppear(perform: loadOnce)
    }

    private func errors(_ field: String) -> [String] { problem?.errors(for: field) ?? [] }

    private func applyUnitDefaults() {
        distanceUnit = isSwim ? (profile?.swimUnit.rawValue ?? "yd") : (profile?.distanceUnit.rawValue ?? "km")
        poolUnit = profile?.swimUnit.rawValue ?? "yd"
        environment = isSwim ? "pool" : ""
    }

    private func loadOnce() {
        guard !loaded else { return }
        loaded = true
        guard let a = existing else {
            if let initialSport { sport = initialSport }
            applyUnitDefaults()
            return
        }
        sport = a.sport
        applyUnitDefaults()
        name = a.name
        startedAt = a.startedAt
        notes = a.notes
        environment = a.environment
        if let m = a.distanceM { distance = Self.number(m / Self.metresPer[distanceUnit]!) }
        if let s = a.timerSeconds { moving = DurationInput(seconds: s) }
        if let s = a.elapsedSeconds { elapsed = DurationInput(seconds: s) }
        if let s = a.activeSwimSeconds { swimming = DurationInput(seconds: s) }
        if let m = a.elevationGainM { elevation = Self.number(m / Self.metresPer[elevationUnit]!) }
        if let m = a.poolLengthM, let unit = Self.metresPer[a.poolLengthUnit] {
            poolUnit = a.poolLengthUnit
            poolLength = Self.number(m / unit)
        }
    }

    private static func number(_ value: Double) -> String {
        value.formatted(.number.precision(.fractionLength(0...2)).grouping(.never))
    }

    private static func parse(_ text: String) -> Double? {
        let trimmed = text.trimmingCharacters(in: .whitespaces).replacingOccurrences(of: ",", with: ".")
        return trimmed.isEmpty ? nil : Double(trimmed)
    }

    private func save() async {
        var local: [String: [String]] = [:]
        for (field, text) in [("distance", distance), ("elevation_gain", elevation), ("pool_length", poolLength)]
        where !text.isEmpty && Self.parse(text) == nil {
            local[field] = ["Enter a number."]
        }
        for (field, input) in [("timer_seconds", moving), ("elapsed_seconds", elapsed), ("active_swim_seconds", swimming)]
        where input.isInvalid {
            local[field] = ["Enter whole hours, minutes, and seconds."]
        }
        if !local.isEmpty {
            problem = .rejected(message: "Please check the highlighted fields.", fields: local)
            return
        }
        let input = ManualActivityInput(
            sport: sport, name: name, startedAt: startedAt,
            distance: Self.parse(distance), distanceUnit: distanceUnit,
            timerSeconds: moving.seconds, elapsedSeconds: isSwim ? nil : elapsed.seconds,
            elevationGain: isSwim ? nil : Self.parse(elevation), elevationUnit: isSwim ? nil : elevationUnit,
            environment: environment,
            poolLength: isSwim && environment == "pool" ? Self.parse(poolLength) : nil,
            poolLengthUnit: isSwim && environment == "pool" ? poolUnit : nil,
            activeSwimSeconds: isSwim ? swimming.seconds : nil,
            notes: notes
        )
        busy = true
        defer { busy = false }
        do {
            if let existing {
                _ = try await session.replaceActivity(id: existing.id, with: input)
            } else {
                _ = try await session.logActivity(input)
            }
            done()
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }
}

/// Hours, minutes, and seconds typed separately; empty means "not entered".
struct DurationInput: Equatable {
    var hours = ""
    var minutes = ""
    var secondsText = ""

    init() {}

    init(seconds: Double) {
        let total = Int(seconds.rounded())
        hours = total >= 3600 ? "\(total / 3600)" : ""
        minutes = "\((total % 3600) / 60)"
        secondsText = total % 60 == 0 ? "" : "\(total % 60)"
    }

    private var parts: [String] { [hours, minutes, secondsText].map { $0.trimmingCharacters(in: .whitespaces) } }
    var isEmpty: Bool { parts.allSatisfy(\.isEmpty) }
    var isInvalid: Bool { !isEmpty && seconds == nil }

    var seconds: Double? {
        guard !isEmpty else { return nil }
        let values = parts.map { $0.isEmpty ? 0 : Int($0) }
        guard let h = values[0], let m = values[1], let s = values[2], h >= 0, m >= 0, s >= 0, m < 60 || h == 0, s < 60 else { return nil }
        let total = h * 3600 + m * 60 + s
        return total > 0 ? Double(total) : nil
    }
}

struct DurationField: View {
    let label: String
    var hint: String?
    @Binding var value: DurationInput
    var errors: [String] = []

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(label).font(Typeface.label).accessibilityHidden(true)
            if let hint { Text(hint).font(Typeface.callout).foregroundStyle(.inkMuted).accessibilityHidden(true) }
            HStack(spacing: Spacing.s) {
                part($value.hours, "h", "hours")
                part($value.minutes, "min", "minutes")
                part($value.secondsText, "s", "seconds")
            }
            ForEach(errors, id: \.self) { FieldError(text: $0) }
        }
    }

    private func part(_ text: Binding<String>, _ unit: String, _ spoken: String) -> some View {
        HStack(spacing: Spacing.xs) {
            TextField("0", text: text)
                .keyboardType(.numberPad)
                .multilineTextAlignment(.trailing)
                .padding(.horizontal, Spacing.m)
                .frame(width: 72, height: Metrics.touch)
                .background(.surface, in: .rect(cornerRadius: Metrics.radius))
                .overlay(RoundedRectangle(cornerRadius: Metrics.radius)
                    .stroke(errors.isEmpty ? Color.inkFaint : Color.danger, lineWidth: errors.isEmpty ? 1 : 2))
                .accessibilityLabel("\(label), \(spoken)")
            Text(unit).foregroundStyle(.inkMuted).accessibilityHidden(true)
        }
    }
}
