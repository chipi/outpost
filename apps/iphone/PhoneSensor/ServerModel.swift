import Observation

/// The server's state as the screen reads it.
@MainActor @Observable
final class ServerModel {
    private(set) var snapshot = ServerSnapshot()
    @ObservationIgnored private var server: WireServer?

    func start() {
        guard server == nil else { return }
        let server = WireServer(source: Sources.forThisBuild(), device: .current(), onChange: { [weak self] snapshot in
            Task { @MainActor in self?.snapshot = snapshot }
        })
        self.server = server
        server.start(preferredPort: AppIdentity.preferredPort)
    }

    var port: UInt16? {
        if case .ready(let port) = snapshot.listening { return port }
        return nil
    }
}
