import SwiftUI

@main
struct PhoneSensorApp: App {
    @State private var addresses = AddressModel()
    @State private var server = ServerModel()

    var body: some Scene {
        WindowGroup {
            ContentView(addresses: addresses, server: server)
                .task { server.start() }
        }
    }
}
