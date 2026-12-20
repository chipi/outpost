import Foundation

/// The words on the screen's rows, as pure functions so they are tested and a VoiceOver label is
/// the same text. Colour is never the only carrier of a meaning (PRD-008).
enum ScreenText {
    static let cameraTypes: Set<WireType> = [.color, .depth, .depthConfidence, .pose]

    /// Live, stale, off or failed (PRD-008 "honest status"): a started stream is never "live" unless a sample
    /// was sent in the last interval.
    static func stream(_ type: WireType, stats: StreamStats?, capture: CaptureState) -> String {
        guard let stats else { return "Off" }
        if cameraTypes.contains(type) {
            switch capture.phase {
            case .unavailable: return "Failed, not available on this phone"
            case .failed: return "Failed, the camera stopped"
            case .interrupted: return "Interrupted, nothing is being sent"
            case .off, .running: break
            }
        }
        if stats.rateHz <= 0 { return "Waiting, no samples sent yet" }
        return "Live, \(String(format: "%.1f", stats.rateHz)) Hz, \(stats.drops) dropped"
    }

    static func thermal(_ t: Thermal) -> String {
        switch t {
        case .nominal: return "Nominal"
        case .fair: return "Fair"
        case .serious: return "Serious: the phone is hot. Streams go on unchanged; let it cool"
        case .critical: return "Critical: the phone is very hot. Stop streaming and let it cool"
        }
    }

    static func battery(_ level: Double?, charging: Bool?) -> String {
        guard let level else { return "Unknown" }
        let pct = "\(Int((level * 100).rounded())) percent"
        switch charging {
        case true?: return "\(pct), charging"
        case false?: return "\(pct), not charging"
        case nil: return pct
        }
    }

    static func cpu(_ pct: Double) -> String {
        "\(Int(pct.rounded())) percent of one core"
    }

    /// What needs the operator's attention, one sentence each, in the order of how much it matters.
    static func problems(capture: CaptureState, background: String?) -> [String] {
        var out: [String] = []
        switch capture.phase {
        case .unavailable(let why), .failed(let why): out.append(why)
        case .interrupted: out.append(capture.lastInterruption ?? "The camera was interrupted.")
        case .off, .running: break
        }
        if let background { out.append(background) }
        if case .running = capture.phase, let last = capture.lastInterruption { out.append(last) }
        return out
    }
}

/// The screen stays on while a reader has a stream running (PRD-008 item 8), and only then: the
/// idle timer's cost in heat and battery is unmeasured (RUNBOOK section 6).
enum KeepAwake {
    static func wanted(_ snapshot: ServerSnapshot) -> Bool {
        snapshot.readerConnected && snapshot.streams.keys.contains { $0 != .status }
    }
}
