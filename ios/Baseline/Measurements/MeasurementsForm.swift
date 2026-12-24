import SwiftUI

/// Height, weight, birth year, resting heart rate, inseam, and (for cyclists and
/// triathletes) bike type and crank length. Every question must be answered, but
/// "Not sure" is a valid answer wherever people often don't know.
struct MeasurementsForm: View {
    @Environment(Session.self) private var session
    @Environment(MeasurementStore.self) private var store
    let submitLabel: String
    let onSaved: () -> Void

    @State private var draft = MeasurementDraft(imperial: false, weightInPounds: false)
    @State private var errors: [String: String] = [:]
    @State private var saveProblem: String?
    @State private var loaded = false

    private var profile: Profile? { session.account?.profile }
    private var askBike: Bool {
        guard let views = profile?.views else { return false }
        return views.contains(.cycling) || views.contains(.triathlon)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            FormAlert(message: saveProblem ?? (errors.isEmpty ? nil : "Please check the highlighted fields."))

            Eyebrow("Body")
            if draft.imperial {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text("Height").font(Typeface.label).accessibilityHidden(true)
                    HStack(spacing: Spacing.m) {
                        UnitField(label: "Height, feet", text: $draft.heightFeet, unit: "ft", invalid: errors["height"] != nil)
                        UnitField(label: "Height, inches", text: $draft.heightInches, unit: "in", invalid: errors["height"] != nil)
                    }
                    if let error = errors["height"] { FieldError(text: error) }
                }
            } else {
                MeasureRow(label: "Height", unit: "cm", text: $draft.heightCm, error: errors["height"])
            }
            MeasureRow(label: "Weight", unit: draft.weightInPounds ? "lb" : "kg", text: $draft.weight, error: errors["weight"])
            MeasureRow(label: "Year of birth", unit: nil, text: $draft.birthYear, error: errors["birthYear"],
                       hint: "Used to work out your age, so it stays right over time.", decimals: false)
            MeasureRow(label: "Resting heart rate", unit: "bpm", text: $draft.restingHeartRate, error: errors["restingHeartRate"],
                       hint: "Count your pulse for a full minute just after waking, before getting up.",
                       decimals: false, unknown: $draft.restingHeartRateUnknown)

            Eyebrow("Legs").padding(.top, Spacing.s)
            MeasureRow(label: "Inseam", unit: draft.imperial ? "in" : "cm", text: $draft.inseam, error: errors["inseam"],
                       hint: "Stand barefoot with your back to a wall and measure from the floor to your crotch.",
                       unknown: $draft.inseamUnknown)

            if askBike {
                Eyebrow("Your bike").padding(.top, Spacing.s)
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text("Bike type").font(Typeface.label).accessibilityAddTraits(.isHeader)
                    Text("The bike you ride most.").font(Typeface.callout).foregroundStyle(.inkMuted)
                    FlowLayout {
                        ForEach(BikeType.allCases) { type in
                            Chip(title: type.label, selected: draft.bikeType == type) { draft.bikeType = type }
                        }
                    }
                    if let error = errors["bikeType"] { FieldError(text: error) }
                }
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text("Crank length").font(Typeface.label).accessibilityAddTraits(.isHeader)
                    Text("Usually stamped on the back of the crank arm, for example 172.5.").font(Typeface.callout).foregroundStyle(.inkMuted)
                    FlowLayout {
                        ForEach(MeasurementDraft.crankLengths, id: \.self) { length in
                            Chip(title: "\(MeasurementDraft.text(length)) mm", selected: !draft.crankUnknown && draft.crankLength == length) {
                                draft.crankLength = length
                                draft.crankUnknown = false
                            }
                        }
                        Chip(title: "Not sure", selected: draft.crankUnknown) {
                            draft.crankUnknown = true
                            draft.crankLength = nil
                        }
                    }
                    if let error = errors["crank"] { FieldError(text: error) }
                }
            }

            Text("\(ThisDevice.measurementsKept) These measurements are never sent to Baseline's servers, aren't included in \(ThisDevice.backups), and aren't shared with anyone. They'll be used only by Baseline's own analysis, on this \(ThisDevice.name).")
                .font(Typeface.callout)
                .foregroundStyle(.inkMuted)
                .fixedSize(horizontal: false, vertical: true)

            Button(submitLabel, action: save).buttonStyle(.primary)
        }
        .onAppear(perform: loadOnce)
    }

    private func loadOnce() {
        guard !loaded else { return }
        loaded = true
        let imperial = profile?.distanceUnit == .mi
        let pounds = profile?.weightUnit == .lb
        draft = store.current.map { MeasurementDraft($0, imperial: imperial, weightInPounds: pounds) }
            ?? MeasurementDraft(imperial: imperial, weightInPounds: pounds)
        if store.current == nil, let year = store.suggestedBirthYear {
            draft.birthYear = String(year)
        }
    }

    private func save() {
        saveProblem = nil
        let year = Calendar.current.component(.year, from: Date())
        switch draft.build(askBike: askBike, currentYear: year) {
        case .failure(let invalid):
            errors = invalid.fields
        case .success(let measurements):
            errors = [:]
            do {
                try store.save(measurements)
                onSaved()
            } catch {
                saveProblem = "Your measurements couldn't be saved on this \(ThisDevice.name). Make sure it has free space and try again."
            }
        }
    }
}

/// A labelled number field with its unit and an optional "Not sure" choice.
private struct MeasureRow: View {
    let label: String
    let unit: String?
    @Binding var text: String
    var error: String?
    var hint: String?
    var decimals = true
    var unknown: Binding<Bool>?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text(label).font(Typeface.label).accessibilityHidden(true)
            if let hint {
                Text(hint).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: Spacing.m) {
                UnitField(label: label, text: $text, unit: unit, invalid: error != nil, decimals: decimals)
                    .disabled(unknown?.wrappedValue == true)
                    .opacity(unknown?.wrappedValue == true ? 0.4 : 1)
                if let unknown {
                    Toggle(isOn: unknown) { Text("Not sure") }
                        .toggleStyle(CheckboxToggleStyle())
                        .fixedSize()
                        .onChange(of: unknown.wrappedValue) { _, isUnknown in if isUnknown { text = "" } }
                }
            }
            if let error { FieldError(text: error) }
        }
    }
}

private struct UnitField: View {
    let label: String
    @Binding var text: String
    let unit: String?
    var invalid = false
    var decimals = true

    var body: some View {
        HStack(spacing: Spacing.s) {
            TextField("", text: $text)
                .keyboardType(decimals ? .decimalPad : .numberPad)
                .font(Typeface.body)
                .monospacedDigit()
                .padding(.horizontal, Spacing.m)
                .frame(width: 110, height: Metrics.touch)
                .background(.surface, in: .rect(cornerRadius: Metrics.radius))
                .overlay(RoundedRectangle(cornerRadius: Metrics.radius)
                    .stroke(invalid ? Color.danger : Color.inkFaint, lineWidth: invalid ? 2 : 1))
                .accessibilityLabel(label)
            if let unit { Text(unit).foregroundStyle(.inkMuted).accessibilityHidden(true) }
        }
    }
}

/// Shown on launch when a signed-in athlete has no measurements on this iPhone
/// (a new device, or after deleting them). The app continues once they're saved.
struct MeasurementsGate: View {
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.xl) {
                    Wordmark()
                    VStack(alignment: .leading, spacing: Spacing.s) {
                        Text("Your measurements").font(Typeface.title).accessibilityAddTraits(.isHeader)
                        Text("Baseline needs a few measurements to personalise its analysis. Answer “Not sure” where you don't know.")
                            .foregroundStyle(.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    MeasurementsForm(submitLabel: "Continue") {}
                }
                .padding(Spacing.l)
            }
            .scrollDismissesKeyboard(.interactively)
            .softTopEdge()
            .pageBackground()
            .toolbar(.hidden, for: .navigationBar)
        }
    }
}
