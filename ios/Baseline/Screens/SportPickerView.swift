import SwiftUI

/// Choose a main sport from four square cards, then optionally track others.
/// This only personalizes navigation; it can be changed at any time.
struct SportPickerView: View {
    @Environment(Session.self) private var session
    let profile: Profile
    let submitLabel: String
    let onSaved: () -> Void

    @State private var primary: Sport?
    @State private var additional: Set<Sport> = []
    @State private var powerlifting = false
    @State private var problem: String?
    @State private var busy = false
    @State private var loaded = false

    private static let hints: [Sport: String] = [
        .cycling: "Rides, trainer sessions, and intervals",
        .running: "Runs, routes, and repeat efforts",
        .strength: "Exercises, sets, reps, and weight",
        .triathlon: "Swim, bike, and run together",
    ]

    private var chosen: Set<Sport> {
        var all = additional
        if let primary { all.insert(primary) }
        return all
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            FormAlert(message: problem)

            VStack(alignment: .leading, spacing: Spacing.m) {
                Text("Main sport").font(Typeface.label).accessibilityAddTraits(.isHeader)
                LazyVGrid(columns: [GridItem(.flexible(), spacing: Spacing.m), GridItem(.flexible())], spacing: Spacing.m) {
                    ForEach(Sport.allCases) { sport in
                        SportCard(sport: sport, selected: primary == sport) {
                            primary = sport
                            additional.remove(sport)
                        }
                    }
                }
                if chosen.contains(.triathlon) {
                    Text("Triathlon adds swimming, cycling, and running views, plus one timeline that shows them together.")
                        .font(Typeface.callout)
                        .foregroundStyle(.inkMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            if let primary {
                VStack(alignment: .leading, spacing: 0) {
                    Text("Also track (optional)").font(Typeface.label).accessibilityAddTraits(.isHeader)
                        .padding(.bottom, Spacing.m)
                    Rule()
                    ForEach(Sport.allCases.filter { $0 != primary }) { sport in
                        let included = impliedByTriathlon(sport)
                        Toggle(isOn: included ? .constant(true) : binding(for: sport)) {
                            HStack(spacing: Spacing.m) {
                                SportIcon(sport: sport.view, size: 30)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(sport.view.label)
                                    Text(included ? "Included with Triathlon" : Self.hints[sport] ?? "")
                                        .font(Typeface.callout).foregroundStyle(.inkMuted)
                                }
                            }
                        }
                        .toggleStyle(CheckboxToggleStyle())
                        .disabled(included)
                        .opacity(included ? 0.6 : 1)
                        Rule()
                    }
                }
            }

            if chosen.contains(.strength) {
                VStack(alignment: .leading, spacing: 0) {
                    Text("Strength focus").font(Typeface.label).accessibilityAddTraits(.isHeader)
                        .padding(.bottom, Spacing.m)
                    Rule()
                    Toggle(isOn: $powerlifting) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Powerlifting emphasis")
                            Text("Put squat, bench press, and deadlift first").font(Typeface.callout).foregroundStyle(.inkMuted)
                        }
                    }
                    .toggleStyle(CheckboxToggleStyle())
                    Rule()
                }
            }

            Text("This only changes what Baseline shows first. You can change it at any time in Profile.")
                .font(Typeface.callout)
                .foregroundStyle(.inkMuted)
                .fixedSize(horizontal: false, vertical: true)

            Button(busy ? "Saving…" : submitLabel) { Task { await save() } }
                .buttonStyle(.primary)
                .disabled(busy)
        }
        .onAppear {
            guard !loaded else { return }
            loaded = true
            primary = profile.primary
            additional = Set(profile.additionalSports)
            powerlifting = profile.powerliftingEmphasis
        }
    }

    /// Triathlon already shows the cycling and running views, so those aren't separate choices.
    private func impliedByTriathlon(_ sport: Sport) -> Bool {
        chosen.contains(.triathlon) && (sport == .cycling || sport == .running)
    }

    private func binding(for sport: Sport) -> Binding<Bool> {
        Binding(
            get: { additional.contains(sport) },
            set: { on in if on { additional.insert(sport) } else { additional.remove(sport) } }
        )
    }

    private func save() async {
        guard let primary else {
            problem = "Choose your main sport to continue."
            return
        }
        busy = true
        problem = nil
        do {
            try await session.updateProfile(ProfileChanges(
                primarySport: primary,
                additionalSports: Sport.allCases.filter { additional.contains($0) && $0 != primary && !impliedByTriathlon($0) },
                powerliftingEmphasis: chosen.contains(.strength) ? powerlifting : profile.powerliftingEmphasis
            ))
            onSaved()
        } catch {
            problem = (error as? APIError ?? .unreachable).errorDescription
        }
        busy = false
    }
}

private struct SportCard: View {
    let sport: Sport
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            // The square takes the column's width; the content sits centred inside it.
            Rectangle()
                .fill(selected ? Color.surfaceRaised : Color.surface)
                .aspectRatio(1, contentMode: .fit)
                .overlay {
                    VStack(spacing: Spacing.m) {
                        SportIcon(sport: sport.view, size: 64)
                        Text(sport.view.label).font(Typeface.title2)
                    }
                }
                .clipShape(.rect(cornerRadius: Metrics.radius))
            .overlay(
                RoundedRectangle(cornerRadius: Metrics.radius)
                    .stroke(selected ? Color.ink : Color.ruleStrong, lineWidth: selected ? 2 : 1)
            )
            .overlay(alignment: .topTrailing) {
                if selected {
                    Text("MAIN").font(Typeface.caption).tracking(1).padding(Spacing.s)
                }
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(sport.view.label)
        .accessibilityHint("Sets your main sport")
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}
