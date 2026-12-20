import ARKit

/// ARKit's tracking state to WIRE.md's three (`normal`, `limited` with a reason, `not_available`).
/// The app sends every state with the pose; the reader publishes only `normal` and counts the rest
/// (`libs/sensor/CONTRACT.md`), so nothing is filtered here.
enum TrackingMap {
    static func state(_ state: ARCamera.TrackingState) -> (tracking: Tracking, reason: String?) {
        switch state {
        case .normal: return (.normal, nil)
        case .notAvailable: return (.notAvailable, nil)
        case .limited(let reason): return (.limited, name(reason))
        }
    }

    static func name(_ reason: ARCamera.TrackingState.Reason) -> String {
        switch reason {
        case .initializing: return "initializing"
        case .excessiveMotion: return "excessive_motion"
        case .insufficientFeatures: return "insufficient_features"
        case .relocalizing: return "relocalizing"
        @unknown default: return "unknown"
        }
    }
}

/// ARKit's failures in a sentence that names the cause and the fix (PRD-008 item 10).
enum CaptureErrors {
    static func message(for error: Error) -> String {
        guard let ar = error as? ARError else { return "The camera session stopped: \(error.localizedDescription)" }
        return message(for: ar.code)
    }

    static func message(for code: ARError.Code) -> String {
        switch code {
        case .cameraUnauthorized:
            return "The camera is refused. Allow Camera for Phone Sensor in Settings, then reopen the app."
        case .unsupportedConfiguration:
            return "This iPhone cannot run ARKit with LiDAR depth."
        case .sensorUnavailable, .sensorFailed:
            return "A camera or LiDAR sensor is not available. Close other apps that use the camera, then ask for the stream again."
        case .worldTrackingFailed:
            return "ARKit lost its tracking and stopped. Ask for the stream again, with the phone pointed at a lit, detailed scene."
        default:
            return "ARKit stopped (error \(code.rawValue)). Ask for the stream again."
        }
    }
}
