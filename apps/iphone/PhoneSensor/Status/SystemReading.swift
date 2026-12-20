import Foundation
import UIKit

/// What the phone says about itself, behind a protocol so the model's fields are tested with a fake.
protocol SystemReading: Sendable {
    func thermal() -> Thermal
    /// The process's CPU time so far, seconds, user plus system, every thread it ever had.
    func cpuSeconds() -> Double
    func battery() -> (level: Double?, charging: Bool?)
}

extension Thermal {
    init(_ state: ProcessInfo.ThermalState) {
        switch state {
        case .nominal: self = .nominal
        case .fair: self = .fair
        case .serious: self = .serious
        case .critical: self = .critical
        @unknown default: self = .critical
        }
    }
}

enum BatteryMap {
    /// `UIDevice.batteryLevel` is -1 when monitoring is off or the level is unknown.
    static func level(_ raw: Float) -> Double? {
        raw >= 0 && raw <= 1 ? Double(raw) : nil
    }

    static func charging(_ state: UIDevice.BatteryState) -> Bool? {
        switch state {
        case .charging, .full: return true
        case .unplugged: return false
        case .unknown: return nil
        @unknown default: return nil
        }
    }
}

/// The app's CPU use from the process's CPU time over wall time: percent of one core, summed over
/// cores, so 200 is two cores busy (WIRE.md). The first call has no interval and says 0.
struct CPUMeter {
    private var last: (cpu: Double, wall: Double)?

    mutating func percent(cpu: Double, wall: Double) -> Double {
        defer { last = (cpu, wall) }
        guard let last, wall > last.wall else { return 0 }
        return max(0, (cpu - last.cpu) / (wall - last.wall) * 100)
    }
}

enum ProcessCPU {
    /// Mach `task_info`: threads that ended are in `MACH_TASK_BASIC_INFO`, live ones in
    /// `TASK_THREAD_TIMES_INFO`; the sum matched `getrusage` in a check on the Mac (2026-12-20).
    static func seconds() -> Double {
        func secs(_ t: time_value_t) -> Double { Double(t.seconds) + Double(t.microseconds) / 1e6 }
        var total = 0.0
        var basic = mach_task_basic_info()
        var basicCount = mach_msg_type_number_t(MemoryLayout<mach_task_basic_info>.size / MemoryLayout<integer_t>.size)
        let a = withUnsafeMutablePointer(to: &basic) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(basicCount)) {
                task_info(mach_task_self_, task_flavor_t(MACH_TASK_BASIC_INFO), $0, &basicCount)
            }
        }
        if a == KERN_SUCCESS { total += secs(basic.user_time) + secs(basic.system_time) }
        var live = task_thread_times_info()
        var liveCount = mach_msg_type_number_t(MemoryLayout<task_thread_times_info>.size / MemoryLayout<integer_t>.size)
        let b = withUnsafeMutablePointer(to: &live) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(liveCount)) {
                task_info(mach_task_self_, task_flavor_t(TASK_THREAD_TIMES_INFO), $0, &liveCount)
            }
        }
        if b == KERN_SUCCESS { total += secs(live.user_time) + secs(live.system_time) }
        return total
    }
}

/// The battery as `UIDevice` says it. `UIDevice` is main-actor, so the monitor keeps the latest from
/// the main actor's notifications and any thread reads it from the box.
final class BatteryBox: @unchecked Sendable {
    private let lock = NSLock()
    private var value: (level: Double?, charging: Bool?) = (nil, nil)

    var current: (level: Double?, charging: Bool?) { lock.withLock { value } }
    func set(level: Double?, charging: Bool?) { lock.withLock { value = (level, charging) } }
}

@MainActor
final class BatteryMonitor {
    let box = BatteryBox()
    private var tokens: [any NSObjectProtocol] = []

    init() {
        UIDevice.current.isBatteryMonitoringEnabled = true
        refresh()
        for name in [UIDevice.batteryLevelDidChangeNotification, UIDevice.batteryStateDidChangeNotification] {
            tokens.append(NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.refresh() }
            })
        }
    }

    private func refresh() {
        let d = UIDevice.current
        box.set(level: BatteryMap.level(d.batteryLevel), charging: BatteryMap.charging(d.batteryState))
    }
}

struct LiveSystem: SystemReading {
    let batteryBox: BatteryBox

    func thermal() -> Thermal { Thermal(ProcessInfo.processInfo.thermalState) }
    func cpuSeconds() -> Double { ProcessCPU.seconds() }
    func battery() -> (level: Double?, charging: Bool?) { batteryBox.current }
}
