import SwiftUI

@main
struct PhoneSensorApp: App {
    @State private var addresses = AddressModel()

    var body: some Scene {
        WindowGroup {
            ContentView(addresses: addresses)
        }
    }
}
