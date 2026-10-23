import SwiftUI

/// Training-zone colours, chosen to read on the dark gradient. The conventional
/// grey → blue → green → yellow → orange → red ramp, so riders used to other apps
/// recognise it. Colour is never the only cue: zones are always labelled.
enum ZoneColor {
    static func power(_ zone: Int) -> Color {
        switch zone {
        case 1: Color(hex: 0x9AA6AF)  // active recovery
        case 2: Color(hex: 0x4DA3E0)  // endurance
        case 3: Color(hex: 0x4CC38A)  // tempo
        case 4: Color(hex: 0xF2C14E)  // threshold
        case 5: Color(hex: 0xF28A35)  // VO2max
        case 6: Color(hex: 0xE5483B)  // anaerobic
        default: Color(hex: 0xC2185B) // neuromuscular
        }
    }

    static func heartRate(_ zone: Int) -> Color {
        zone >= 5 ? Color(hex: 0xE5483B) : power(zone)
    }

    static let heartLine = Color(hex: 0xFF7A6B)
}
