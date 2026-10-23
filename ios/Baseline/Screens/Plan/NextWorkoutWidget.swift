import SwiftUI

enum PlanRoute: Hashable {
    case nextWorkout
    case trainingZones
}

extension View {
    /// The view a zoom transition grows from (iOS 18+; a normal push before that).
    @ViewBuilder
    func zoomSource(id: String, in namespace: Namespace.ID) -> some View {
        if #available(iOS 18.0, *) { matchedTransitionSource(id: id, in: namespace) } else { self }
    }

    @ViewBuilder
    func zoomDestination(id: String, in namespace: Namespace.ID) -> some View {
        if #available(iOS 18.0, *) { navigationTransition(.zoom(sourceID: id, in: namespace)) } else { self }
    }
}

/// The "Next workout" card on the main page, styled like an iPhone widget.
/// Tapping it expands into the full explanation (NextWorkoutView).
struct NextWorkoutWidget: View {
    @Environment(Session.self) private var session
    let namespace: Namespace.ID
    @State private var state: NextWorkoutState?
    @State private var failed = false

    var body: some View {
        Group {
            if let state, state.status == "needs_ftp" {
                NavigationLink(value: PlanRoute.trainingZones) { needsFtp(state) }
            } else if let recommendation = state?.recommendation {
                NavigationLink(value: PlanRoute.nextWorkout) { ready(recommendation, scheduled: state?.scheduled ?? []) }
            } else if failed {
                shell { Text("Your next workout couldn't be loaded.").foregroundStyle(.inkMuted) }
            } else {
                shell { Text("Choosing your next workout…").foregroundStyle(.inkMuted) }
            }
        }
        .buttonStyle(.plain)
        .zoomSource(id: "next-workout", in: namespace)
        .task(id: session.dataVersion) {
            do {
                state = try await session.nextWorkout()
                failed = false
            } catch {
                failed = state == nil
            }
        }
    }

    private func shell(@ViewBuilder _ content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            HStack {
                Text("NEXT WORKOUT").font(Typeface.caption).tracking(1.2).foregroundStyle(.inkMuted)
                Spacer()
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.inkMuted)
                    .accessibilityHidden(true)
            }
            content()
        }
        .padding(Spacing.l)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.white.opacity(0.10), in: .rect(cornerRadius: 22))
        .overlay(RoundedRectangle(cornerRadius: 22).stroke(Color.white.opacity(0.22), lineWidth: 1))
        .contentShape(.rect(cornerRadius: 22))
    }

    private func ready(_ recommendation: Recommendation, scheduled: [ScheduledWorkout]) -> some View {
        let workout = recommendation.workout
        return shell {
            VStack(alignment: .leading, spacing: Spacing.s) {
                HStack(alignment: .firstTextBaseline) {
                    Text(workout.name).font(Typeface.title2)
                    Spacer()
                    if let duration = workout.duration {
                        Label(duration, systemImage: "stopwatch").font(Typeface.callout).labelStyle(.titleAndIcon)
                    }
                }
                if let steps = workout.steps {
                    WorkoutProfileChart(steps: steps, compact: true).frame(height: 54)
                }
                Text(recommendation.headline)
                    .font(Typeface.callout)
                    .foregroundStyle(.inkMuted)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                HStack(spacing: Spacing.xs) {
                    Text("Why this workout").underline()
                    if let next = scheduled.first, let name = next.workout?.name {
                        Spacer()
                        Text("Scheduled: \(name), \(next.when.lowercased())").foregroundStyle(.inkMuted).lineLimit(1)
                    }
                }
                .font(Typeface.callout)
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityHint("Shows why this workout was chosen")
    }

    private func needsFtp(_ state: NextWorkoutState) -> some View {
        shell {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Set your FTP").font(Typeface.title2)
                Text(state.message ?? "Baseline needs your FTP to suggest workouts with the right power targets.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).multilineTextAlignment(.leading)
                Text("Set training zones").font(Typeface.callout).underline()
            }
        }
    }
}
