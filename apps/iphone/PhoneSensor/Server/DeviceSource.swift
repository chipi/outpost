import Foundation

/// The phone's own sensors as a `SampleSource`: ARKit's colour, depth, confidence and pose
/// (`CaptureSession`), Core Motion's IMU (`MotionSource`) and the once-a-second status
/// (`StatusModel`). `hello` offers only what this phone can do; what it cannot is said on the screen.
final class DeviceSource: SampleSource, @unchecked Sendable {
    let streams: [WireType: StreamInfo]
    static let statusHz = 1.0

    private let capture = CaptureSession()
    private let motion = MotionSource()
    private let status: StatusModel
    private let queue = DispatchQueue(label: "phone-sensor.status")
    private let lock = NSLock()
    private var emitter: (@Sendable (WireMessage) -> Void)?
    private var dropper: (@Sendable (WireType) -> Void)?
    private var timer: DispatchSourceTimer?

    init(status: StatusModel) {
        self.status = status
        var offered = CaptureSession.streams()
        if motion.isAvailable { offered[.imu] = StreamInfo(hz: MotionSource.hz) }
        offered[.status] = StreamInfo(hz: Self.statusHz)
        streams = offered
        let support = CaptureSession.support()
        if let problem = CaptureSession.problem(support) {
            status.setCapture(CaptureState(phase: .unavailable(problem)))
        }
        capture.attach(emit: { [weak self] in self?.send($0) }, dropped: { [weak self] in self?.drop($0) },
                       onState: { [weak status] in status?.setCapture($0) })
        motion.attach { [weak self] in self?.send($0) }
    }

    func attach(_ emit: @escaping @Sendable (WireMessage) -> Void) { lock.withLock { emitter = emit } }
    func attachDrops(_ dropped: @escaping @Sendable (WireType) -> Void) { lock.withLock { dropper = dropped } }

    private func send(_ message: WireMessage) { lock.withLock { emitter }?(message) }
    private func drop(_ type: WireType) { lock.withLock { dropper }?(type) }

    func start(_ types: Set<WireType>) {
        capture.start(types.intersection(CaptureSession.types))
        if types.contains(.imu) { motion.start() }
        if types.contains(.status) { startStatus() }
    }

    func stop(_ types: Set<WireType>) {
        capture.stop(types.intersection(CaptureSession.types))
        if types.contains(.imu) { motion.stop() }
        if types.contains(.status) { stopStatus() }
    }

    private func startStatus() {
        queue.async { [weak self] in
            guard let self, self.timer == nil else { return }
            let t = DispatchSource.makeTimerSource(queue: self.queue)
            t.schedule(deadline: .now(), repeating: 1 / Self.statusHz)
            t.setEventHandler { [weak self] in
                guard let self else { return }
                self.send(.status(self.status.wireSample(tNs: PhoneClock.nowNs())))
            }
            t.resume()
            self.timer = t
        }
    }

    private func stopStatus() {
        queue.async { [weak self] in
            self?.timer?.cancel()
            self?.timer = nil
        }
    }
}
