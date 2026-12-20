import Foundation

/// Where samples come from. The server asks for a type to be captured only while a reader has it
/// started, and sets `seq` itself, so a source emits messages with `seq` 0.
protocol SampleSource: AnyObject, Sendable {
    /// What the phone can send: `hello`'s `streams`.
    var streams: [WireType: StreamInfo] { get }
    func attach(_ emit: @escaping @Sendable (WireMessage) -> Void)
    func start(_ types: Set<WireType>)
    func stop(_ types: Set<WireType>)
}

/// The phone before its capture is built (ARKit is P-4, Core Motion P-5, status P-6): nothing to
/// send, so every `start` is answered with an error.
final class NoSource: SampleSource {
    let streams: [WireType: StreamInfo] = [:]
    func attach(_ emit: @escaping @Sendable (WireMessage) -> Void) {}
    func start(_ types: Set<WireType>) {}
    func stop(_ types: Set<WireType>) {}
}

enum Sources {
    /// The simulator has no camera, LiDAR or motion hardware: it gets the synthetic source, so the
    /// wire can be exercised there. A device build never contains it.
    static func forThisBuild() -> SampleSource {
        #if targetEnvironment(simulator)
        return SyntheticSource()
        #else
        return NoSource()
        #endif
    }
}
