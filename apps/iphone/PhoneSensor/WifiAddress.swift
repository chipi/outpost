import Foundation
import Network
import Observation

/// The IPv4 address of the Wi-Fi interface (`en0` on iOS), or nil when it has none.
enum WifiAddress {
    static func current() -> String? {
        var head: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&head) == 0, let first = head else { return nil }
        defer { freeifaddrs(head) }
        var cursor: UnsafeMutablePointer<ifaddrs>? = first
        while let entry = cursor {
            defer { cursor = entry.pointee.ifa_next }
            let flags = Int32(entry.pointee.ifa_flags)
            guard flags & IFF_UP != 0, flags & IFF_LOOPBACK == 0,
                  let sa = entry.pointee.ifa_addr, sa.pointee.sa_family == UInt8(AF_INET),
                  String(cString: entry.pointee.ifa_name) == "en0" else { continue }
            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            let rc = getnameinfo(sa, socklen_t(sa.pointee.sa_len), &host, socklen_t(host.count), nil, 0, NI_NUMERICHOST)
            if rc == 0 { return String(decoding: host.prefix { $0 != 0 }.map { UInt8(bitPattern: $0) }, as: UTF8.self) }
        }
        return nil
    }
}

/// The address the screen shows, refreshed when the network path changes.
@MainActor @Observable
final class AddressModel {
    private(set) var address: String? = WifiAddress.current()
    @ObservationIgnored private let monitor = NWPathMonitor()

    init() {
        monitor.pathUpdateHandler = { [weak self] _ in
            Task { @MainActor in self?.address = WifiAddress.current() }
        }
        monitor.start(queue: DispatchQueue(label: "phone-sensor.path"))
    }

    deinit { monitor.cancel() }
}
