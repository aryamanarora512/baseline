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
