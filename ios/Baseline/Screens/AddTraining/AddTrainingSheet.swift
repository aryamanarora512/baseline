import SwiftUI

/// What the + button opens: choose what you did, then log it. The chosen flow
/// replaces the chooser in the same sheet; its Cancel closes the sheet.
struct AddTrainingSheet: View {
    let close: () -> Void
    @State private var choice: Choice?

    private enum Choice: Equatable {
        case strength, manual(String), fit
    }

    var body: some View {
        NavigationStack {
            switch choice {
            case nil: chooser
            case .strength: StrengthLogFlow(done: close)
            case .manual(let sport): ManualActivityForm(initialSport: sport, done: close)
            case .fit: ImportFitFlow(done: close)
            }
        }
    }

    private var chooser: some View {
        Page {
            Text("What did you do?").font(Typeface.title2).accessibilityAddTraits(.isHeader)
            LazyVGrid(columns: [GridItem(.flexible(), spacing: Spacing.m), GridItem(.flexible(), spacing: Spacing.m)],
                      spacing: Spacing.m) {
                tile(.strength, "Weightlifting", "Exercises, sets, weight, and reps") { choice = .strength }
                tile(.cycling, "Ride", "Distance, time, and elevation") { choice = .manual("cycling") }
                tile(.running, "Run", "Distance, time, and elevation") { choice = .manual("running") }
                tile(.swimming, "Swim", "Distance, pool, and swim time") { choice = .manual("swimming") }
            }
            VStack(alignment: .leading, spacing: 0) {
                Eyebrow("Or bring it in from a device").padding(.bottom, Spacing.s)
                Rule()
                row("Import a FIT file", "A ride, run, or swim exported from Garmin, Wahoo, or another app.",
                    symbol: "doc.badge.plus") { choice = .fit }
                NavigationLink {
                    Page { DataSourcesView() }
                        .navigationTitle("Garmin and Wahoo")
                        .navigationBarTitleDisplayMode(.inline)
                } label: {
                    rowLabel("Garmin and Wahoo", "Why automatic sync isn't available yet, and how to export a file instead.",
                             symbol: "info.circle")
                }
                .buttonStyle(.plain)
                .overlay(alignment: .bottom) { Rule() }
            }
        }
        .navigationTitle("Add training")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel", action: close) } }
    }

    private func tile(_ sport: SportView, _ title: String, _ detail: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                SportIcon(sport: sport, size: 40)
                Spacer(minLength: Spacing.s)
                Text(title).font(Typeface.headline)
                Text(detail).font(Typeface.caption).foregroundStyle(.inkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, minHeight: 136, alignment: .topLeading)
            .card(padding: Spacing.l)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }

    private func row(_ title: String, _ detail: String, symbol: String, action: @escaping () -> Void) -> some View {
        Button(action: action) { rowLabel(title, detail, symbol: symbol) }
            .buttonStyle(.plain)
            .overlay(alignment: .bottom) { Rule() }
    }

    private func rowLabel(_ title: String, _ detail: String, symbol: String) -> some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            Image(systemName: symbol).font(.system(size: 20)).frame(width: 28).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(Typeface.headline)
                Text(detail).font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
        }
        .padding(.vertical, Spacing.l)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// The round + in the Progress header.
struct AddTrainingPlusButton: View {
    @State private var showing = false

    var body: some View {
        Button { showing = true } label: {
            Image(systemName: "plus")
                .font(.system(size: 20, weight: .medium))
                .foregroundStyle(.ink)
                .frame(width: 44, height: 44)
                .background(.surface, in: .circle)
                .overlay(Circle().stroke(Color.cardBorder, lineWidth: 1))
                .contentShape(.circle)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Add training")
        .sheet(isPresented: $showing) { AddTrainingSheet { showing = false } }
    }
}
