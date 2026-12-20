import CoreMotion

/// The IMU from Core Motion's device motion: accelerometer and gyroscope fused and bias-corrected,
/// with the attitude, and the magnetometer's field when it is calibrated (RFC-0047 section 3).
///
/// The handler runs on its own queue and hands each sample to `emit` without waiting; the server's
/// outbox keeps the ring (section 5). Core Motion's `timestamp` is seconds since boot, the clock
/// ARKit's frames use (WIRE.md; the first on-device check).
final class MotionSource: @unchecked Sendable {
    static let hz = 100.0

    var isAvailable: Bool { manager.isDeviceMotionAvailable }

    private let manager = CMMotionManager()
    private let queue = OperationQueue()
    private let lock = NSLock()
    private var emit: (@Sendable (WireMessage) -> Void)?
    private var running = false

    init() {
        queue.name = "phone-sensor.motion"
        queue.maxConcurrentOperationCount = 1
        queue.qualityOfService = .userInteractive
    }

    func attach(emit: @escaping @Sendable (WireMessage) -> Void) {
        lock.withLock { self.emit = emit }
    }

    func start() {
        let go: Bool = lock.withLock {
            guard !running, manager.isDeviceMotionAvailable else { return false }
            running = true
            return true
        }
        guard go else { return }
        manager.deviceMotionUpdateInterval = 1 / Self.hz
        // The arbitrary-yaw frame with the corrected magnetometer is the one that reports a calibrated field.
        let frame: CMAttitudeReferenceFrame = CMMotionManager.availableAttitudeReferenceFrames().contains(.xArbitraryCorrectedZVertical)
            ? .xArbitraryCorrectedZVertical : .xArbitraryZVertical
        manager.startDeviceMotionUpdates(using: frame, to: queue) { [weak self] motion, _ in
            guard let self, let motion, let emit = self.lock.withLock({ self.emit }) else { return }
            emit(.imu(Self.sample(motion)))
        }
    }

    func stop() {
        let was: Bool = lock.withLock { let r = running; running = false; return r }
        if was { manager.stopDeviceMotionUpdates() }
    }

    static func sample(_ m: CMDeviceMotion) -> ImuSample {
        let g = m.gravity, u = m.userAcceleration, r = m.rotationRate, q = m.attitude.quaternion
        return ImuSample(
            seq: 0, tNs: PhoneClock.ns(fromSeconds: m.timestamp),
            accelMps2: Conversions.accelMps2(user: [u.x, u.y, u.z], gravity: [g.x, g.y, g.z]),
            gyroRps: [r.x, r.y, r.z],
            magUt: magneticField(m.magneticField),
            attitudeQ: [q.x, q.y, q.z, q.w])
    }

    /// Microtesla when Core Motion says the field is calibrated, else nil: an uncalibrated field is
    /// off by a hard-iron offset and would be read as a heading.
    static func magneticField(_ f: CMCalibratedMagneticField) -> [Double]? {
        f.accuracy == .uncalibrated ? nil : [f.field.x, f.field.y, f.field.z]
    }
}
