import SwiftUI

/// Log a weightlifting session, or edit one: choose the exercises you did, then
/// dial in each set's weight and reps. Weights are in the profile's weight unit;
/// the server stores kilograms.
struct StrengthLogFlow: View {
    @Environment(Session.self) private var session
    var existing: Activity?
    let done: () -> Void

    @State private var catalog: ExerciseCatalog?
    @State private var problem: String?
    @State private var chosen: [String] = []
    @State private var exercises: [DraftExercise] = []
    @State private var startedAt = Date()
    @State private var name = ""
    @State private var notes = ""
    @State private var dial: DialTarget?
    @State private var addingExercises = false
    @State private var confirmingDiscard = false
    @State private var saveProblem: APIError?
    @State private var busy = false

    private var unit: WeightUnit { existing?.strength?.weightUnit ?? catalog?.weightUnit ?? .kg }
    private var setCount: Int { exercises.reduce(0) { $0 + $1.sets.count } }

    var body: some View {
        Group {
            if let catalog {
                if exercises.isEmpty && existing == nil {
                    picker(catalog)
                } else {
                    editor(catalog)
                }
            } else if let problem {
                Page {
                    FormAlert(message: problem)
                    Button("Try again") { Task { await load() } }.buttonStyle(.secondary)
                }
            } else {
                ProgressView("Loading exercises").frame(maxWidth: .infinity, maxHeight: .infinity).pageBackground()
            }
        }
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button("Cancel") {
                    if setCount > 0 && existing == nil { confirmingDiscard = true } else { done() }
                }
            }
        }
        .confirmationDialog("Discard this session?", isPresented: $confirmingDiscard, titleVisibility: .visible) {
            Button("Discard \(setCount) set\(setCount == 1 ? "" : "s")", role: .destructive, action: done)
        } message: {
            Text("Nothing has been saved yet.")
        }
        .sheet(item: $dial) { target in
            if let index = exercises.firstIndex(where: { $0.id == target.exercise }) {
                SetEntrySheet(exercise: $exercises[index], unit: unit, editing: target.set) { dial = nil }
            }
        }
        .sheet(isPresented: $addingExercises) {
            if let catalog { addExercisesSheet(catalog) }
        }
        .interactiveDismissDisabled(setCount > 0)
        .task { if catalog == nil { await load() } }
    }

    // MARK: Choosing exercises

    private func picker(_ catalog: ExerciseCatalog) -> some View {
        Page {
            Text("Pick the exercises you did, in order. Next, you'll dial in each set's weight and reps.")
                .foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            ExercisePicker(entries: catalog.exercises, chosen: $chosen)
        }
        .navigationTitle("Choose exercises")
        .safeAreaInset(edge: .bottom) {
            Button(chosen.isEmpty ? "Choose at least one" : "Log \(chosen.count) exercise\(chosen.count == 1 ? "" : "s")") {
                add(chosen, from: catalog)
                chosen = []
                if let first = exercises.first { dial = DialTarget(exercise: first.id, set: nil) }
            }
            .buttonStyle(.primary)
            .disabled(chosen.isEmpty)
            .padding(.horizontal, Spacing.l)
            .padding(.vertical, Spacing.m)
            .background(.ultraThinMaterial)
        }
    }

    private func addExercisesSheet(_ catalog: ExerciseCatalog) -> some View {
        let present = Set(exercises.map(\.id))
        return NavigationStack {
            Page {
                ExercisePicker(entries: catalog.exercises.filter { !present.contains($0.id) }, chosen: $chosen)
            }
            .navigationTitle("Add exercises")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { chosen = []; addingExercises = false }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Add") {
                        let first = chosen.first
                        add(chosen, from: catalog)
                        chosen = []
                        addingExercises = false
                        if let first { Task { try? await Task.sleep(for: .milliseconds(450)); dial = DialTarget(exercise: first, set: nil) } }
                    }
                    .disabled(chosen.isEmpty)
                }
            }
        }
    }

    private func add(_ keys: [String], from catalog: ExerciseCatalog) {
        for key in keys where !exercises.contains(where: { $0.id == key }) {
            if let entry = catalog.exercises.first(where: { $0.id == key }) {
                exercises.append(DraftExercise(info: entry.info, last: entry.last))
            }
        }
    }

    // MARK: The session

    private func editor(_ catalog: ExerciseCatalog) -> some View {
        Page {
            FormAlert(message: saveProblem?.errorDescription)
            ForEach($exercises) { $exercise in
                ExerciseSetsCard(exercise: $exercise, unit: unit) { set in
                    dial = DialTarget(exercise: exercise.id, set: set)
                } remove: {
                    exercises.removeAll { $0.id == exercise.id }
                }
            }
            if exercises.count < catalog.exercises.count {
                Button { addingExercises = true } label: { Label("Add an exercise", systemImage: "plus") }
                    .buttonStyle(.secondary)
            }
            DatePicker("Started", selection: $startedAt, in: ...Date())
                .font(Typeface.label)
                .accessibilityHint("Date and time in your time zone")
            LabeledField(label: "Name (optional)", errors: saveProblem?.errors(for: "name") ?? []) {
                TextField("", text: $name, prompt: Text("e.g. Leg day").foregroundStyle(Color.inkFaint))
            }
            LabeledField(label: "Notes (optional)", errors: saveProblem?.errors(for: "notes") ?? []) {
                TextField("", text: $notes, axis: .vertical).lineLimit(1...5).padding(.vertical, Spacing.s)
            }
            Button(busy ? "Saving…" : saveTitle) { Task { await save() } }
                .buttonStyle(.primary)
                .disabled(busy || setCount == 0)
            if setCount == 0 {
                Text("Add at least one set to save.").font(Typeface.callout).foregroundStyle(.inkMuted)
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .navigationTitle(existing == nil ? "Weightlifting" : "Edit session")
    }

    private var saveTitle: String {
        existing == nil ? "Save session (\(setCount) set\(setCount == 1 ? "" : "s"))" : "Save changes"
    }

    // MARK: Loading and saving

    private func load() async {
        problem = nil
        do {
            let loaded = try await session.exerciseCatalog()
            if let existing, let detail = existing.strength {
                startedAt = existing.startedAt
                name = existing.name
                notes = existing.notes
                exercises = detail.exercises.compactMap { group in
                    guard let entry = loaded.exercises.first(where: { $0.id == group.key }) else { return nil }
                    // Exact stored values, not snapped to the dial, so an untouched set saves unchanged.
                    let sets = group.sets.map {
                        DraftSet(weight: (WeightText.from(kg: $0.weightKg, to: detail.weightUnit) * 100).rounded() / 100,
                                 reps: $0.reps)
                    }
                    return DraftExercise(info: entry.info, last: nil, sets: sets)
                }
            }
            catalog = loaded
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
    }

    private func save() async {
        busy = true
        defer { busy = false }
        let input = StrengthSessionInput(
            startedAt: startedAt, name: name, notes: notes, weightUnit: unit,
            sets: exercises.flatMap { exercise in
                exercise.sets.map { StrengthSetInput(exercise: exercise.id, weight: $0.weight, reps: $0.reps) }
            }
        )
        do {
            if let existing {
                _ = try await session.replaceStrength(id: existing.id, with: input)
            } else {
                _ = try await session.logStrength(input)
            }
            done()
        } catch {
            saveProblem = error as? APIError ?? .unreachable
        }
    }
}

// MARK: - Session state

/// One exercise in the session being logged, with its sets so far.
struct DraftExercise: Identifiable, Equatable {
    var info: ExerciseInfo
    var last: CatalogEntry.LastSession?
    var sets: [DraftSet] = []
    var id: String { info.key }

    static func == (a: DraftExercise, b: DraftExercise) -> Bool { a.info == b.info && a.sets == b.sets }

    /// Where the dial starts for a new set: the previous set, else the same set last
    /// session, else an empty bar, a light dumbbell, or body weight.
    func suggestion(unit: WeightUnit) -> (weight: Double, reps: Int) {
        if let previous = sets.last { return (previous.weight, previous.reps) }
        if let last, !last.sets.isEmpty {
            let match = last.sets[min(sets.count, last.sets.count - 1)]
            return (match.weight, match.reps)
        }
        switch info.equipment {
        case "barbell": return (unit == .lb ? 45 : 20, 8)
        case "dumbbell": return (unit == .lb ? 20 : 10, 8)
        default: return (0, 8)
        }
    }
}

struct DraftSet: Identifiable, Equatable {
    var id = UUID()
    var weight: Double
    var reps: Int
}

/// The set the dial is open for; `set` is nil when adding a new one.
struct DialTarget: Identifiable, Equatable {
    let exercise: String
    let set: UUID?
    var id: String { "\(exercise)-\(set?.uuidString ?? "new")" }
}

/// Weights as the app shows them before the server has formatted them.
enum WeightText {
    static let kilogramsPerPound = 0.45359237

    static func from(kg: Double, to unit: WeightUnit) -> Double {
        unit == .lb ? kg / kilogramsPerPound : kg
    }

    static func number(_ value: Double) -> String {
        value.formatted(.number.precision(.fractionLength(0...1)))
    }

    static func load(_ weight: Double, unit: WeightUnit, bodyweight: Bool) -> String {
        if bodyweight { return weight == 0 ? "Body weight" : "+\(number(weight)) \(unit.rawValue)" }
        return "\(number(weight)) \(unit.rawValue)"
    }

    static func set(_ set: DraftSet, unit: WeightUnit, bodyweight: Bool) -> String {
        "\(load(set.weight, unit: unit, bodyweight: bodyweight)) × \(set.reps)"
    }
}

// MARK: - Pieces

/// Multi-select list of catalog exercises. Selection order is the session order,
/// shown as a number on each chosen row.
struct ExercisePicker: View {
    let entries: [CatalogEntry]
    @Binding var chosen: [String]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Rule()
            ForEach(entries) { entry in
                let position = chosen.firstIndex(of: entry.id)
                Button {
                    if let position { chosen.remove(at: position) } else { chosen.append(entry.id) }
                } label: {
                    HStack(alignment: .top, spacing: Spacing.m) {
                        ZStack {
                            Circle().stroke(Color.inkFaint, lineWidth: 1.5)
                            if let position {
                                Circle().fill(Color.cream)
                                Text("\(position + 1)").font(Typeface.label).foregroundStyle(.onCream)
                            }
                        }
                        .frame(width: 28, height: 28)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(entry.info.name).font(Typeface.headline)
                            Text(entry.info.muscles).font(Typeface.caption).foregroundStyle(.inkMuted)
                            if let last = entry.last {
                                Text("Last: \(last.label) · \(last.sets.prefix(3).map(\.display).joined(separator: ", "))\(last.sets.count > 3 ? " …" : "")")
                                    .font(Typeface.caption).foregroundStyle(.inkMuted)
                            }
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(.vertical, Spacing.m)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .overlay(alignment: .bottom) { Rule() }
                .accessibilityAddTraits(position != nil ? .isSelected : [])
                .accessibilityHint(position.map { "Chosen, number \($0 + 1)" } ?? "")
                .sensoryFeedback(.selection, trigger: position)
            }
        }
    }
}

/// One exercise's sets in the session, each tappable to adjust on the dial.
private struct ExerciseSetsCard: View {
    @Binding var exercise: DraftExercise
    let unit: WeightUnit
    let openDial: (UUID?) -> Void
    let remove: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(exercise.info.name).font(Typeface.headline)
                    Text(exercise.info.muscles).font(Typeface.caption).foregroundStyle(.inkMuted)
                }
                Spacer()
                Menu {
                    Button("Remove exercise", systemImage: "trash", role: .destructive, action: remove)
                } label: {
                    Image(systemName: "ellipsis").frame(width: 44, height: 32).contentShape(.rect)
                }
                .accessibilityLabel("Options for \(exercise.info.name)")
            }
            if let last = exercise.last {
                Text("Last time, \(last.label): \(last.sets.map(\.display).joined(separator: ", "))")
                    .font(Typeface.caption).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            VStack(spacing: 0) {
                ForEach(Array(exercise.sets.enumerated()), id: \.element.id) { number, set in
                    Button { openDial(set.id) } label: {
                        HStack {
                            Text("\(number + 1)").font(Typeface.label).frame(width: 28, alignment: .leading)
                            Text(WeightText.set(set, unit: unit, bodyweight: exercise.info.bodyweight)).monospacedDigit()
                            Spacer()
                            Image(systemName: "dial.low").font(.footnote).foregroundStyle(.inkMuted).accessibilityHidden(true)
                        }
                        .padding(.vertical, Spacing.s)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .overlay(alignment: .bottom) { Rule() }
                    .accessibilityLabel("Set \(number + 1), \(WeightText.set(set, unit: unit, bodyweight: exercise.info.bodyweight))")
                    .accessibilityHint("Opens the dial to change it")
                }
            }
            Button { openDial(nil) } label: { Label("Add set", systemImage: "plus") }
                .buttonStyle(.secondary)
                .padding(.top, Spacing.xs)
        }
        .card(padding: Spacing.l)
    }
}

/// The dial: weight and reps for one set. Adding keeps the dial open with the
/// same numbers, ready for the next set.
struct SetEntrySheet: View {
    @Binding var exercise: DraftExercise
    let unit: WeightUnit
    let editing: UUID?
    let close: () -> Void

    @State private var weight: Double
    @State private var reps: Double
    @State private var addedCount = 0

    init(exercise: Binding<DraftExercise>, unit: WeightUnit, editing: UUID?, close: @escaping () -> Void) {
        _exercise = exercise
        self.unit = unit
        self.editing = editing
        self.close = close
        let current = exercise.wrappedValue
        if let editing, let set = current.sets.first(where: { $0.id == editing }) {
            _weight = State(initialValue: set.weight)
            _reps = State(initialValue: Double(set.reps))
        } else {
            let suggestion = current.suggestion(unit: unit)
            _weight = State(initialValue: suggestion.weight)
            _reps = State(initialValue: Double(suggestion.reps))
        }
    }

    private var weightScale: DialScale { .weight(unit, bodyweight: exercise.info.bodyweight) }
    private var setNumber: Int {
        if let editing, let index = exercise.sets.firstIndex(where: { $0.id == editing }) { return index + 1 }
        return exercise.sets.count + 1
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.xl) {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Text(exercise.info.name).font(Typeface.title2)
                        Text(editing == nil ? "Set \(setNumber)" : "Editing set \(setNumber)")
                            .font(Typeface.callout).foregroundStyle(.inkMuted)
                            .contentTransition(.numericText())
                    }

                    VStack(spacing: Spacing.s) {
                        Eyebrow(exercise.info.bodyweight ? "Added weight" : "Weight").frame(maxWidth: .infinity, alignment: .leading)
                        readout(
                            exercise.info.bodyweight && weight == 0 ? "Body weight"
                                : "\(exercise.info.bodyweight ? "+" : "")\(WeightText.number(weight))",
                            unit: exercise.info.bodyweight && weight == 0 ? nil : unit.rawValue,
                            value: weight,
                            minus: { weight = weightScale.clamp(weight - weightScale.step) },
                            plus: { weight = weightScale.clamp(weight + weightScale.step) },
                            what: "weight"
                        )
                        RulerDial(label: exercise.info.bodyweight ? "Added weight" : "Weight", value: $weight, scale: weightScale) {
                            exercise.info.bodyweight && $0 == 0 ? "Body weight only" : "\(WeightText.number($0)) \(unit == .lb ? "pounds" : "kilograms")"
                        }
                    }

                    VStack(spacing: Spacing.s) {
                        Eyebrow("Reps").frame(maxWidth: .infinity, alignment: .leading)
                        readout("\(Int(reps))", unit: reps == 1 ? "rep" : "reps", value: reps,
                                minus: { reps = DialScale.reps.clamp(reps - 1) },
                                plus: { reps = DialScale.reps.clamp(reps + 1) },
                                what: "reps")
                        RulerDial(label: "Reps", value: $reps, scale: .reps) { "\(Int($0)) reps" }
                    }

                    Label(exercise.info.howToLog, systemImage: "lightbulb")
                        .font(Typeface.callout).foregroundStyle(.inkMuted)
                        .fixedSize(horizontal: false, vertical: true)

                    VStack(spacing: Spacing.m) {
                        if editing == nil {
                            Button("Add set \(setNumber)") { add() }.buttonStyle(.primary)
                        } else {
                            Button("Save set") { update() }.buttonStyle(.primary)
                            Button("Delete set") { delete() }.buttonStyle(.destructive)
                        }
                    }

                    if editing == nil && !exercise.sets.isEmpty {
                        VStack(alignment: .leading, spacing: Spacing.xs) {
                            Eyebrow("Logged so far")
                            Text(exercise.sets.map { WeightText.set($0, unit: unit, bodyweight: exercise.info.bodyweight) }
                                .joined(separator: " · "))
                                .font(Typeface.callout).monospacedDigit()
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .accessibilityElement(children: .combine)
                    }
                }
                .padding(Spacing.l)
            }
            .pageBackground()
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done", action: close) }
            }
            .sensoryFeedback(.success, trigger: addedCount)
        }
        .presentationDetents([.large])
        .presentationDragIndicator(.visible)
    }

    private func readout(_ text: String, unit: String?, value: Double, minus: @escaping () -> Void, plus: @escaping () -> Void,
                         what: String) -> some View {
        HStack {
            stepButton("minus", label: "Less \(what)", action: minus)
            Spacer()
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                Text(text)
                    .font(Typeface.display)
                    .monospacedDigit()
                    .contentTransition(.numericText(value: value))
                    .animation(.snappy(duration: 0.2), value: value)
                if let unit {
                    Text(unit).font(Typeface.title2).foregroundStyle(.inkMuted)
                }
            }
            .lineLimit(1)
            .minimumScaleFactor(0.6)
            .accessibilityHidden(true)  // the dial below reads the value
            Spacer()
            stepButton("plus", label: "More \(what)", action: plus)
        }
    }

    private func stepButton(_ symbol: String, label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 18, weight: .semibold))
                .frame(width: 48, height: 48)
                .background(.surface, in: .circle)
                .overlay(Circle().stroke(Color.chipBorder, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
    }

    private func add() {
        withAnimation(.snappy) { exercise.sets.append(DraftSet(weight: weight, reps: Int(reps))) }
        addedCount += 1
    }

    private func update() {
        if let editing, let index = exercise.sets.firstIndex(where: { $0.id == editing }) {
            exercise.sets[index].weight = weight
            exercise.sets[index].reps = Int(reps)
        }
        close()
    }

    private func delete() {
        exercise.sets.removeAll { $0.id == editing }
        close()
    }
}
