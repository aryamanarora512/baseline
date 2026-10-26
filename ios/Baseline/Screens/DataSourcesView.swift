import SwiftUI

/// Ways to bring training into Baseline, each with its real status today.
///
/// Automatic Garmin/Wahoo sync needs each company's developer approval, which
/// Baseline doesn't have. Until it does, these rows say so plainly and point to
/// file export instead. Nothing here ever shows a provider as "connected".
struct DataSourcesView: View {
    @State private var importing = false
    @State private var logging = false
    @State private var lifting = false

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("File import or automatic sync?").font(Typeface.headline).accessibilityAddTraits(.isHeader)
                Text("A **file import** copies one activity you've exported from another app. An **automatic sync** would bring in new activities from your Garmin or Wahoo account as you record them.")
                Text("Automatic sync needs approval from each company, so it isn't available yet. Baseline will never ask for your Garmin or Wahoo password.")
            }
            .font(Typeface.callout)
            .fixedSize(horizontal: false, vertical: true)
            .card(padding: Spacing.l)

            VStack(alignment: .leading, spacing: 0) {
                Eyebrow("From your devices").padding(.bottom, Spacing.s)
                Rule()
                SourceRow(
                    name: "Garmin",
                    description: "On the Garmin Connect website, export the original file from an activity. It downloads as a .zip; unzip it (the Files app can do this) and import the .fit file inside.",
                    unavailable: "Automatic sync unavailable — import a file instead.",
                    help: ("Garmin's export instructions", "https://support.garmin.com/en-US/?faq=W1TvTPW8JZ6LfJSfK512Q8")
                )
                SourceRow(
                    name: "Wahoo",
                    description: "Share the activity's .fit file from the Wahoo app, then import it. Menu names differ between app versions.",
                    unavailable: "Automatic sync unavailable — import a file instead.",
                    help: ("Wahoo's sharing help", "https://support.wahoofitness.com/hc/en-us/articles/204280874")
                )
            }

            VStack(alignment: .leading, spacing: 0) {
                Eyebrow("Add training now").padding(.bottom, Spacing.s)
                Rule()
                SourceRow(name: "Import a FIT file",
                          description: "Rides, runs, and swims, including pool lengths and multisport files. One file at a time.",
                          action: ("Choose a file", { importing = true }))
                SourceRow(name: "Log manually",
                          description: "Enter a ride, run, or swim yourself.",
                          action: ("Log an activity", { logging = true }))
                SourceRow(name: "Log weightlifting",
                          description: "Pick your exercises, then dial in each set's weight and reps.",
                          action: ("Log a session", { lifting = true }))
            }

            VStack(alignment: .leading, spacing: 0) {
                Eyebrow("Coming later").padding(.bottom, Spacing.s)
                Rule()
                SourceRow(name: "Weightlifting from a spreadsheet",
                          description: "Past sessions in Baseline's CSV format, instead of typing them in.",
                          status: "Not available yet")
                SourceRow(name: "Try sample data",
                          description: "Explore with example sessions that are labeled and kept separate from your own.",
                          status: "Not available yet")
            }
        }
        .sheet(isPresented: $importing) {
            NavigationStack { ImportFitFlow { importing = false } }
        }
        .sheet(isPresented: $logging) {
            NavigationStack { ManualActivityForm { logging = false } }
        }
        .sheet(isPresented: $lifting) {
            NavigationStack { StrengthLogFlow { lifting = false } }
        }
    }
}

private struct SourceRow: View {
    let name: String
    let description: String
    var status: String?
    var unavailable: String?
    var help: (String, String)?
    var action: (String, () -> Void)?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            HStack(alignment: .firstTextBaseline) {
                Text(name).font(Typeface.headline)
                Spacer()
                if let status {
                    Text(status.uppercased()).font(Typeface.caption).tracking(0.8).foregroundStyle(.inkMuted)
                }
            }
            Text(description).font(Typeface.callout).foregroundStyle(.inkMuted)
            if let unavailable {
                Text(unavailable).font(Typeface.callout)
            }
            if let help, let url = URL(string: help.1) {
                Link(destination: url) {
                    HStack(spacing: Spacing.xs) {
                        Text(help.0).underline()
                        Image(systemName: "arrow.up.right").font(.caption).accessibilityHidden(true)
                    }
                    .font(Typeface.callout)
                }
                .accessibilityHint("Opens in Safari")
            }
            if let action {
                Button(action.0, action: action.1).buttonStyle(.secondary).padding(.top, Spacing.xs)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(.vertical, Spacing.l)
        .overlay(alignment: .bottom) { Rule() }
        .accessibilityElement(children: .contain)
    }
}
