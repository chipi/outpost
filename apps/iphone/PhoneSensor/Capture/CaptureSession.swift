import ARKit
import AVFoundation

/// ARKit world tracking with scene depth: colour, depth, depth confidence and pose (RFC-0047 section 3).
///
/// The delegate rule (section 5): ARKit's delegate never waits on the network or on a JPEG. It
/// converts the small things (the pose, depth, confidence: tens of kilobytes) and returns, and it
/// hands the colour frame's pixel buffer, not the `ARFrame`, to a one-slot mailbox that a separate
/// queue encodes from. A frame that finds the slot full displaces the older one, and the displacement
/// is a counted drop. The pixel buffer is held for one encode, a few milliseconds (not measured), and
/// is the one thing retained from ARKit's pool.
///
/// Demand-driven: the session runs only while one of colour, depth, confidence or pose is started,
/// and carries scene depth only while depth or confidence is.
final class CaptureSession: NSObject, ARSessionDelegate, @unchecked Sendable {
    static let types: Set<WireType> = [.color, .depth, .depthConfidence, .pose]
    /// Scene depth's size is not given by Apple's pages read; RFC-0046 I2 gives 256 x 192 from a
    /// third-party document. The frames carry their real size, hello's is this assumption until a phone says.
    static let assumedDepth = (width: 256, height: 192)
    static let depthHz = 15.0

    enum Support: Equatable {
        case ok
        case noLiDAR
        case noARKit(simulator: Bool)
    }

    static func support() -> Support {
        guard ARWorldTrackingConfiguration.isSupported else {
            #if targetEnvironment(simulator)
            return .noARKit(simulator: true)
            #else
            return .noARKit(simulator: false)
            #endif
        }
        return ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth) ? .ok : .noLiDAR
    }

    static func problem(_ support: Support) -> String? {
        switch support {
        case .ok: return nil
        case .noLiDAR: return "This iPhone has no LiDAR scanner, so colour, depth and pose are not offered. The IMU and status still work."
        case .noARKit(simulator: true): return "ARKit cannot run in the simulator: it has no camera or LiDAR, so colour, depth and pose are not offered."
        case .noARKit(simulator: false): return "ARKit is not supported on this iPhone, so colour, depth and pose are not offered."
        }
    }

    /// What `hello` offers from here: the four types, or none. The frame rate is the default video
    /// format's, which the pose follows; colour and depth are decimated to 15 Hz.
    static func streams() -> [WireType: StreamInfo] {
        guard support() == .ok else { return [:] }
        let format = ARWorldTrackingConfiguration().videoFormat
        let color = Conversions.colorSize(for: (Int(format.imageResolution.width), Int(format.imageResolution.height)))
        let fps = Double(format.framesPerSecond)
        let depth = assumedDepth
        return [
            .color: StreamInfo(hz: min(ColorDefaults.hz, fps), width: color.width, height: color.height),
            .depth: StreamInfo(hz: min(depthHz, fps), width: depth.width, height: depth.height),
            .depthConfidence: StreamInfo(hz: min(depthHz, fps), width: depth.width, height: depth.height),
            .pose: StreamInfo(hz: fps),
        ]
    }

    private struct ColorJob: @unchecked Sendable {
        let buffer: CVPixelBuffer
        let tNs: Int
        let intrinsics: CameraIntrinsics
        let source: (width: Int, height: Int)
    }

    private let session = ARSession()
    /// ARKit's callbacks and every field below that the queue names run here, one at a time.
    private let arQueue = DispatchQueue(label: "phone-sensor.arkit", qos: .userInitiated)
    private let encodeQueue = DispatchQueue(label: "phone-sensor.jpeg", qos: .utility)
    private let encoder = JPEGEncoder()
    private let lock = NSLock()
    private var mailbox = Mailbox<ColorJob>()

    private var emit: (@Sendable (WireMessage) -> Void)?
    private var dropped: (@Sendable (WireType) -> Void)?
    private var onState: (@Sendable (CaptureState) -> Void)?

    // arQueue only
    private var wanted: Set<WireType> = []
    private var running = false
    private var withDepth = false
    private var colorGate = Decimator(hz: ColorDefaults.hz)
    private var depthGate = Decimator(hz: depthHz)
    private var state = CaptureState()
    private var lastTransform: [Double] = Conversions.columnMajor(matrix_identity_float4x4)

    override init() {
        super.init()
        session.delegate = self
        session.delegateQueue = arQueue
    }

    /// Before the first `start`: the closures are read from ARKit's queue and the encode queue without a lock.
    func attach(emit: @escaping @Sendable (WireMessage) -> Void, dropped: @escaping @Sendable (WireType) -> Void,
                onState: @escaping @Sendable (CaptureState) -> Void) {
        arQueue.async {
            self.emit = emit
            self.dropped = dropped
            self.onState = onState
        }
    }

    func start(_ types: Set<WireType>) {
        arQueue.async { self.wanted.formUnion(types.intersection(Self.types)); self.apply() }
    }

    func stop(_ types: Set<WireType>) {
        arQueue.async { self.wanted.subtract(types); self.apply() }
    }

    // MARK: the session's life (arQueue)

    private func apply() {
        let needed = !wanted.isEmpty
        let depth = wanted.contains(.depth) || wanted.contains(.depthConfidence)
        guard needed else {
            if running { session.pause(); running = false }
            lock.withLock { mailbox.clear() }
            state.phase = .off
            state.tracking = .notAvailable
            state.reason = nil
            return publish()
        }
        if case .unavailable = state.phase { return }
        let auth = AVCaptureDevice.authorizationStatus(for: .video)
        if auth == .denied || auth == .restricted {
            state.phase = .failed(CaptureErrors.message(for: .cameraUnauthorized))
            return publish()
        }
        if running, depth == withDepth { return }
        let configuration = ARWorldTrackingConfiguration()
        if depth { configuration.frameSemantics.insert(.sceneDepth) }
        // A fresh session puts the world's origin where it starts (WIRE.md); changing depth mid-run does not move it.
        session.run(configuration, options: running ? [] : [.resetTracking, .removeExistingAnchors])
        if !running {
            colorGate.reset()
            depthGate.reset()
        }
        running = true
        withDepth = depth
        state.phase = .running
        publish()
    }

    private func publish() {
        onState?(state)
    }

    // MARK: ARSessionDelegate (arQueue)

    func session(_ session: ARSession, didUpdate frame: ARFrame) {
        let t = PhoneClock.ns(fromSeconds: frame.timestamp)
        let camera = frame.camera
        let (tracking, reason) = TrackingMap.state(camera.trackingState)
        lastTransform = Conversions.columnMajor(camera.transform)
        if state.phase != .running || state.tracking != tracking || state.reason != reason {
            state.phase = .running
            state.tracking = tracking
            state.reason = reason
            publish()
        }
        guard let emit else { return }
        if wanted.contains(.pose) {
            emit(.pose(PoseSample(seq: 0, tNs: t, transform: lastTransform, tracking: tracking, reason: reason)))
        }
        let image = (width: Int(camera.imageResolution.width), height: Int(camera.imageResolution.height))
        let k = Self.intrinsics(camera)
        if wanted.contains(.color), colorGate.take(t) {
            let job = ColorJob(buffer: frame.capturedImage, tNs: t, intrinsics: k, source: image)
            if lock.withLock({ mailbox.put(job) }) { dropped?(.color) }
            encodeQueue.async { self.encodeColor() }
        }
        if wanted.contains(.depth) || wanted.contains(.depthConfidence), let depth = frame.sceneDepth, depthGate.take(t) {
            emitDepth(depth, t: t, intrinsics: k, image: image, emit: emit)
        }
    }

    private func emitDepth(_ depth: ARDepthData, t: Int, intrinsics k: CameraIntrinsics, image: (width: Int, height: Int),
                           emit: @Sendable (WireMessage) -> Void) {
        let map = depth.depthMap
        let w = CVPixelBufferGetWidth(map), h = CVPixelBufferGetHeight(map)
        if wanted.contains(.depth) {
            CVPixelBufferLockBaseAddress(map, .readOnly)
            defer { CVPixelBufferUnlockBaseAddress(map, .readOnly) }
            if let base = CVPixelBufferGetBaseAddress(map) {
                let mm = Conversions.millimetres(metres: base, width: w, height: h, bytesPerRow: CVPixelBufferGetBytesPerRow(map))
                emit(.depth(DepthFrame(seq: 0, tNs: t, width: w, height: h, intrinsics: Conversions.scaled(k, from: image, to: (w, h)), millimetres: mm)))
            }
        }
        if wanted.contains(.depthConfidence), let conf = depth.confidenceMap {
            CVPixelBufferLockBaseAddress(conf, .readOnly)
            defer { CVPixelBufferUnlockBaseAddress(conf, .readOnly) }
            let cw = CVPixelBufferGetWidth(conf), ch = CVPixelBufferGetHeight(conf)
            if let base = CVPixelBufferGetBaseAddress(conf) {
                let values = Conversions.confidence(base, width: cw, height: ch, bytesPerRow: CVPixelBufferGetBytesPerRow(conf))
                emit(.depthConfidence(DepthConfidenceFrame(seq: 0, tNs: t, width: cw, height: ch, values: values)))
            }
        }
    }

    static func intrinsics(_ camera: ARCamera) -> CameraIntrinsics {
        let m = camera.intrinsics
        return CameraIntrinsics(fx: Double(m[0][0]), fy: Double(m[1][1]), cx: Double(m[2][0]), cy: Double(m[2][1]))
    }

    func sessionWasInterrupted(_ session: ARSession) {
        state.phase = .interrupted
        state.tracking = .notAvailable
        state.reason = nil
        state.lastInterruption = "The camera was interrupted at \(Self.clock()): the app was in the background, or another app has the camera. Streams resume by themselves when it returns."
        publish()
        // RFC-0047 section 6: keep the connection, say it once on the wire.
        if wanted.contains(.pose) {
            emit?(.pose(PoseSample(seq: 0, tNs: PhoneClock.nowNs(), transform: lastTransform, tracking: .notAvailable, reason: nil)))
        }
    }

    func sessionInterruptionEnded(_ session: ARSession) {
        state.phase = running ? .running : .off
        state.lastInterruption = "The camera was interrupted and came back at \(Self.clock())."
        publish()
    }

    func session(_ session: ARSession, didFailWithError error: Error) {
        running = false
        state.phase = .failed(CaptureErrors.message(for: error))
        state.tracking = .notAvailable
        state.reason = nil
        publish()
    }

    private static func clock() -> String {
        Date.now.formatted(date: .omitted, time: .standard)
    }

    // MARK: colour (encodeQueue)

    private func encodeColor() {
        guard let job = lock.withLock({ mailbox.take() }) else { return }
        let size = Conversions.colorSize(for: job.source)
        guard let jpeg = encoder.encode(job.buffer, width: size.width, height: size.height) else {
            dropped?(.color)
            return
        }
        let k = Conversions.scaled(job.intrinsics, from: job.source, to: size)
        emit?(.color(ColorFrame(seq: 0, tNs: job.tNs, width: size.width, height: size.height, intrinsics: k, jpeg: jpeg)))
    }
}
