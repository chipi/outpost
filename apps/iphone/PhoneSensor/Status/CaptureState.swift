import Foundation

/// What the camera side is doing, as the screen and `status` say it.
struct CaptureState: Equatable, Sendable {
    enum Phase: Equatable, Sendable {
        /// Nothing the camera serves is started, so the camera is off.
        case off
        case running
        /// ARKit took the camera away (the app is in the background, or another app has it); it comes back by itself.
        case interrupted
        /// This phone or build cannot do it; the text says why and what to do.
        case unavailable(String)
        /// It stopped with an error; the text says why and what to do.
        case failed(String)
    }

    var phase: Phase = .off
    var tracking: Tracking = .notAvailable
    var reason: String?
    /// The last interruption, kept after it ends so the screen can say it happened.
    var lastInterruption: String?
}

/// The words for the pose's state (PRD-008 item 5).
enum TrackingWords {
    static func text(_ tracking: Tracking, reason: String?, phase: CaptureState.Phase) -> String {
        switch phase {
        case .off: return "Camera off"
        case .interrupted: return "Interrupted, no pose until the camera returns"
        case .unavailable: return "Not available"
        case .failed: return "Stopped"
        case .running:
            switch tracking {
            case .normal: return "Normal"
            case .notAvailable: return "Not available yet"
            case .limited:
                switch reason {
                case "initializing": return "Limited: starting up, move the phone slowly"
                case "excessive_motion": return "Limited: moving too fast"
                case "insufficient_features": return "Limited: too little to see, point at a lit, detailed scene"
                case "relocalizing": return "Limited: finding its place again"
                default: return "Limited"
                }
            }
        }
    }
}
