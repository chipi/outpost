import SwiftUI
import UIKit

/// The one screen. Read-only: the reader alone starts and stops streams (PRD-008, decision 1).
struct ContentView: View {
    let addresses: AddressModel
    let server: ServerModel
    @State private var copied = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var dynamicType

    private var endpoint: String? {
        guard let address = addresses.address, let port = server.port else { return nil }
        return "\(address):\(port)"
    }

    var body: some View {
        List {
            Section("Give this to the reader") {
                addressCard
            }
            let problems = ScreenText.problems(capture: server.phone.capture, background: server.background)
            if !problems.isEmpty {
                Section("Needs attention") {
                    ForEach(problems, id: \.self) { text in
                        Label(text, systemImage: "exclamationmark.triangle")
                            .accessibilityLabel("Needs attention: \(text)")
                    }
                }
            }
            Section("Reader") {
                row("Connection", server.snapshot.readerConnected ? "Reader connected" : "Waiting for a reader")
            }
            Section("Streams") {
                streamRow("Colour", .color)
                streamRow("Depth and confidence", .depth)
                streamRow("IMU", .imu)
                streamRow("Pose", .pose)
                streamRow("Status", .status)
                row("Pose tracking", TrackingWords.text(server.phone.capture.tracking, reason: server.phone.capture.reason,
                                                       phase: server.phone.capture.phase))
            }
            Section("This phone") {
                row("Thermal state", ScreenText.thermal(server.phone.thermal))
                row("Battery", ScreenText.battery(server.phone.battery, charging: server.phone.charging))
                row("App CPU", ScreenText.cpu(server.phone.cpuPct))
            }
            Section {
                Text("Version \(AppIdentity.version)")
                    .foregroundStyle(.secondary)
            }
        }
        .onChange(of: scenePhase) { _, phase in server.sceneChanged(to: phase) }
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
        row(title, ScreenText.stream(type, stats: server.snapshot.streams[type], capture: server.phone.capture))
    }

    /// One labelled row. At the accessibility text sizes the value goes under the title, so a long
    /// value is not squeezed into a column; VoiceOver reads title then value as one element.
    private func row(_ title: String, _ value: String) -> some View {
        Group {
            if dynamicType.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.headline)
                    Text(value).foregroundStyle(.secondary)
                }
            } else {
                LabeledContent(title, value: value)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(title)
        .accessibilityValue(value)
    }
}
