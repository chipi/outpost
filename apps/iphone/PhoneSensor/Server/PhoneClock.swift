import Foundation

/// The one clock. Every message's `t_ns` is the monotonic uptime clock in nanoseconds, the clock
/// ARKit's `ARFrame.timestamp` and Core Motion's `timestamp` count in seconds (WIRE.md; whether the
/// two share it on the 15 Pro is the first on-device check, RFC-0047 section 3). Never wall time.
enum PhoneClock {
    static func nowNs() -> Int {
        Int(clock_gettime_nsec_np(CLOCK_UPTIME_RAW))
    }

    /// The one conversion from a framework's timestamp in seconds.
    static func ns(fromSeconds seconds: TimeInterval) -> Int {
        Int((seconds * 1e9).rounded())
    }
}
