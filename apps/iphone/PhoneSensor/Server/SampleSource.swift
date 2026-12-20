import Foundation

/// Where samples come from. The server asks for a type to be captured only while a reader has it
/// started, and sets `seq` itself, so a source emits messages with `seq` 0.
protocol SampleSource: AnyObject, Sendable {
    /// What the phone can send: `hello`'s `streams`.
    var streams: [WireType: StreamInfo] { get }
    func attach(_ emit: @escaping @Sendable (WireMessage) -> Void)
    /// Called when the source itself gave up on a sample of a type, so the server spends its `seq`
    /// and the reader sees the gap (RFC-0047 section 5).
    func attachDrops(_ dropped: @escaping @Sendable (WireType) -> Void)
    func start(_ types: Set<WireType>)
    func stop(_ types: Set<WireType>)
}

extension SampleSource {
    func attachDrops(_ dropped: @escaping @Sendable (WireType) -> Void) {}
}

enum Sources {
    /// The device build has the phone's own sensors only. The simulator has no camera, LiDAR or motion
    /// hardware: it gets the synthetic source so the wire can be exercised there, unless launched with
    /// `-real-source`, which runs the device source and shows what it says when ARKit is absent. A
    /// device build never contains `SyntheticSource`.
    static func forThisBuild(status: StatusModel) -> SampleSource {
        #if targetEnvironment(simulator)
        if !ProcessInfo.processInfo.arguments.contains("-real-source") {
            status.setCapture(CaptureState(phase: .unavailable("Simulator: it has no camera, LiDAR or motion sensors, so every stream is synthetic. The numbers below are not a phone's.")))
            return SyntheticSource()
        }
        #endif
        return DeviceSource(status: status)
    }
}
