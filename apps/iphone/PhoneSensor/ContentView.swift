import SwiftUI
import UIKit

/// The one screen. Read-only: the reader alone starts and stops streams (PRD-008, decision 1).
struct ContentView: View {
    let addresses: AddressModel
    @State private var copied = false

    private var endpoint: String? {
        addresses.address.map { "\($0):\(AppIdentity.preferredPort)" }
    }

    var body: some View {
        List {
            Section("Give this to the reader") {
                addressCard
            }
            Section("Reader") {
                placeholder("Connection", "Not built yet (step P-3)")
            }
            Section("Streams") {
                ForEach(["Colour", "Depth and confidence", "IMU", "Pose"], id: \.self) { name in
                    placeholder(name, "Off")
                }
                placeholder("Pose tracking", "Not built yet (step P-5)")
            }
            Section("This phone") {
                placeholder("Thermal state", "Not built yet (step P-6)")
                placeholder("Battery", "Not built yet (step P-6)")
                placeholder("App CPU", "Not built yet (step P-6)")
            }
            Section {
                Text("Version \(AppIdentity.version)")
                    .foregroundStyle(.secondary)
            }
        }
    }

    private var addressCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let endpoint {
                Text(addresses.address ?? "")
                    .font(.system(.largeTitle, design: .monospaced, weight: .bold))
                    .minimumScaleFactor(0.5)
                    .lineLimit(1)
                    .textSelection(.enabled)
                    .accessibilityLabel("Address \(addresses.address ?? "")")
                Text("Port \(String(AppIdentity.preferredPort))")
                    .font(.system(.title, design: .monospaced))
                    .accessibilityLabel("Port \(String(AppIdentity.preferredPort))")
                Button {
                    UIPasteboard.general.string = endpoint
                    copied = true
                } label: {
                    Label(copied ? "Copied" : "Copy \(endpoint)", systemImage: copied ? "checkmark" : "doc.on.doc")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .accessibilityLabel("Copy address and port")
            } else {
                Label("No Wi-Fi address", systemImage: "wifi.slash")
                    .font(.title2.bold())
                Text("Join the same Wi-Fi network as the reader, then this screen shows the address.")
                    .foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 4)
    }

    private func placeholder(_ title: String, _ value: String) -> some View {
        LabeledContent(title, value: value)
            .accessibilityElement(children: .combine)
    }
}
