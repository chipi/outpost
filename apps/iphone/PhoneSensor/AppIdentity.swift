import Foundation

enum AppIdentity {
    /// The port the reader is given. A fixed one, so the operator types it once (RFC-0047 section 3).
    static let preferredPort: UInt16 = 8765

    static var version: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0"
    }
}
