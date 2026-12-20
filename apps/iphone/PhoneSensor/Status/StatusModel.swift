import Foundation

/// Everything the screen's "This phone" rows and the wire's `status` say, in one value.
struct StatusFields: Equatable, Sendable {
    var thermal: Thermal = .nominal
    var battery: Double?
    var charging: Bool?
    var cpuPct: Double = 0
    var streams: [WireType: StreamStats] = [:]
    var capture = CaptureState()
}

/// The phone's own health: thermal state, battery, the app's CPU, the per-stream rates and drops, the
/// pose's tracking (RFC-0047 section 4.3). One model feeds the screen (a tick a second on the main
/// actor) and the wire (a tick a second on the source's queue), so they cannot disagree; the lock
/// makes it readable from both.
final class StatusModel: @unchecked Sendable {
    /// Two readers a second apart would otherwise split each CPU interval in two and make the figure jump.
    static let minCPUInterval = 0.5

    private let system: SystemReading
    private let wall: @Sendable () -> Double
    private let lock = NSLock()
    private var meter = CPUMeter()
    private var lastCPUWall: Double?
    private var cpuPct = 0.0
    private var streams: [WireType: StreamStats] = [:]
    private var capture = CaptureState()

    init(system: SystemReading, wall: @escaping @Sendable () -> Double = { Double(PhoneClock.nowNs()) / 1e9 }) {
        self.system = system
        self.wall = wall
    }

    /// Read the phone now. The CPU figure is the average since the last time it was measured, and is
    /// measured at most every `minCPUInterval`.
    func fields() -> StatusFields {
        let battery = system.battery()
        let thermal = system.thermal()
        let now = wall()
        return lock.withLock {
            if lastCPUWall.map({ now - $0 >= Self.minCPUInterval }) ?? true {
                cpuPct = meter.percent(cpu: system.cpuSeconds(), wall: now)
                lastCPUWall = now
            }
            return StatusFields(thermal: thermal, battery: battery.level, charging: battery.charging, cpuPct: cpuPct,
                                streams: streams, capture: capture)
        }
    }

    func setCapture(_ state: CaptureState) { lock.withLock { capture = state } }
    func setStreams(_ new: [WireType: StreamStats]) { lock.withLock { streams = new } }

    /// The wire's status message. `streams` is left empty: the server fills it with what it counted
    /// when it sends, so the drops are the ones the reader sees as gaps.
    func wireSample(tNs: Int) -> StatusSample {
        let f = fields()
        return StatusSample(seq: 0, tNs: tNs, thermal: f.thermal, battery: f.battery, charging: f.charging, cpuPct: f.cpuPct,
                            streams: [:], tracking: f.capture.tracking, reason: f.capture.reason)
    }
}
