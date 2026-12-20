import Foundation
import UIKit

struct DeviceInfo: Sendable {
    var model: String
    var os: String
    var app: String

    @MainActor static func current() -> DeviceInfo {
        DeviceInfo(model: machine(), os: UIDevice.current.systemVersion, app: AppIdentity.version)
    }

    /// `iPhone16,1` on a phone; the simulator reports the host's `arm64`, so its own variable is used.
    static func machine() -> String {
        if let sim = ProcessInfo.processInfo.environment["SIMULATOR_MODEL_IDENTIFIER"] { return "\(sim) (simulator)" }
        var info = utsname()
        uname(&info)
        return withUnsafeBytes(of: &info.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    }
}
