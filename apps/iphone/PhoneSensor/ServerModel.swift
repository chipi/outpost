import Observation
import SwiftUI
import UIKit

/// The server's and the phone's state as the screen reads it.
@MainActor @Observable
final class ServerModel {
    private(set) var snapshot = ServerSnapshot()
    private(set) var phone = StatusFields()
    private(set) var background: String?
    @ObservationIgnored private var server: WireServer?
    @ObservationIgnored private var battery: BatteryMonitor?
    @ObservationIgnored private var status: StatusModel?
    @ObservationIgnored private var ticker: Task<Void, Never>?

    func start() {
        guard server == nil else { return }
        let battery = BatteryMonitor()
        let status = StatusModel(system: LiveSystem(batteryBox: battery.box))
        self.battery = battery
        self.status = status
        let server = WireServer(source: Sources.forThisBuild(status: status), device: .current(), onChange: { [weak self] snapshot in
            Task { @MainActor in self?.apply(snapshot) }
        })
        self.server = server
        server.start(preferredPort: AppIdentity.preferredPort)
        phone = status.fields()
        ticker = Task { @MainActor [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))
                guard let self, let status = self.status else { return }
                self.phone = status.fields()
            }
        }
    }

    var port: UInt16? {
        if case .ready(let port) = snapshot.listening { return port }
        return nil
    }

    private func apply(_ next: ServerSnapshot) {
        snapshot = next
        status?.setStreams(next.streams)
        UIApplication.shared.isIdleTimerDisabled = KeepAwake.wanted(next)
    }

    /// ARKit and Core Motion stop in the background (RUNBOOK section 6): the screen says so when the app returns.
    func sceneChanged(to phase: ScenePhase) {
        let now = Date.now.formatted(date: .omitted, time: .standard)
        switch phase {
        case .background:
            background = "The app went to the background at \(now). The camera and the motion sensors stop there, and the reader gets nothing until the app is in front again."
        case .active:
            if background != nil { background = "The app was in the background and is back at \(now). Streams the reader started resume if ARKit allows." }
        default: break
        }
    }
}
