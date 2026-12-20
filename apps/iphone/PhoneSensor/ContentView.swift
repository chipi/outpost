import SwiftUI
import UIKit

/// The one screen. Read-only: the reader alone starts and stops streams (PRD-008, decision 1).
struct ContentView: View {
    let addresses: AddressModel
    let server: ServerModel
    @State private var copied = false

    private var endpoint: String? {
        guard let address = addresses.address, let port = server.port else { return nil }
        return "\(address):\(port)"
    }

    var body: some View {
        List {
            Section("Give this to the reader") {
                addressCard
            }
            Section("Reader") {
                placeholder("Connection", server.snapshot.readerConnected ? "Reader connected" : "Waiting for a reader")
            }
            Section("Streams") {
                streamRow("Colour", .color)
                streamRow("Depth and confidence", .depth)
                streamRow("IMU", .imu)
                streamRow("Pose", .pose)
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
            if case .failed(let why) = server.snapshot.listening {
                Label("The server is not running", systemImage: "exclamationmark.triangle")
                    .font(.title2.bold())
                Text(why)
                    .foregroundStyle(.secondary)
            } else if let endpoint, let port = server.port {
                Text(addresses.address ?? "")
                    .font(.system(.largeTitle, design: .monospaced, weight: .bold))
                    .minimumScaleFactor(0.5)
                    .lineLimit(1)
                    .textSelection(.enabled)
                    .accessibilityLabel("Address \(addresses.address ?? "")")
                Text("Port \(String(port))")
                    .font(.system(.title, design: .monospaced))
                    .accessibilityLabel("Port \(String(port))")
                if let note = server.snapshot.portNote {
                    Text(note).foregroundStyle(.secondary)
                }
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
            } else if addresses.address != nil {
                ProgressView("Starting the server")
            } else {
                Label("No Wi-Fi address", systemImage: "wifi.slash")
                    .font(.title2.bold())
                Text("Join the same Wi-Fi network as the reader, then this screen shows the address.")
                    .foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 4)
    }

    private func streamRow(_ title: String, _ type: WireType) -> some View {
        let stats = server.snapshot.streams[type]
        let value = stats.map { "Live, \(String(format: "%.1f", $0.rateHz)) Hz, \($0.drops) dropped" } ?? "Off"
        return placeholder(title, value)
    }

    private func placeholder(_ title: String, _ value: String) -> some View {
        LabeledContent(title, value: value)
            .accessibilityElement(children: .combine)
    }
}
