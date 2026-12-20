import Foundation
import Network

struct ServerSnapshot: Equatable, Sendable {
    enum Listening: Equatable, Sendable {
        case starting
        case ready(port: UInt16)
        case failed(String)
    }

    var listening: Listening = .starting
    var portNote: String?
    var readerConnected = false
    /// The started types and what was measured sending them (the same numbers `status` carries).
    var streams: [WireType: StreamStats] = [:]
}

/// The phone's WebSocket server (WIRE.md): `hello` first, then only what the reader starts; one
/// reader at a time. All state is touched on `queue` only, which is also the queue Network.framework
/// calls back on.
final class WireServer: @unchecked Sendable {
    /// The drop policies are the `Outbox`'s (RFC-0047 section 5); a dropped sample's `seq` is spent, so the
    /// reader sees a gap.
    private final class Session: @unchecked Sendable {
        let connection: NWConnection
        var started: Set<WireType> = []
        var seq: [WireType: Int] = [:]
        var outbox = Outbox()
        var window: [WireType: Int] = [:]
        var windowStart = PhoneClock.nowNs()
        var rates: [WireType: Double] = [:]
        init(_ connection: NWConnection) { self.connection = connection }
    }

    private let queue = DispatchQueue(label: "phone-sensor.wire-server")
    private let source: SampleSource
    private let device: DeviceInfo
    private let onChange: @Sendable (ServerSnapshot) -> Void
    private var listener: NWListener?
    private var session: Session?
    private var snapshot = ServerSnapshot()
    private var ticker: DispatchSourceTimer?
    private var preferredPort: UInt16?

    init(source: SampleSource, device: DeviceInfo, onChange: @escaping @Sendable (ServerSnapshot) -> Void) {
        self.source = source
        self.device = device
        self.onChange = onChange
        source.attach { [weak self] message in
            guard let self else { return }
            self.queue.async { self.emit(message) }
        }
        source.attachDrops { [weak self] type in
            guard let self else { return }
            self.queue.async { self.sourceDropped(type) }
        }
    }

    /// Listen on `port`; if it is busy, on a port the system picks, and say so. `nil` asks for the system's.
    func start(preferredPort: UInt16?) {
        queue.async { [weak self] in
            guard let self else { return }
            self.preferredPort = preferredPort
            self.launch(port: preferredPort.flatMap(NWEndpoint.Port.init(rawValue:)) ?? .any)
            let timer = DispatchSource.makeTimerSource(queue: self.queue)
            timer.schedule(deadline: .now() + 1, repeating: 1)
            timer.setEventHandler { [weak self] in self?.tick() }
            timer.resume()
            self.ticker = timer
        }
    }

    func stop() {
        queue.async {
            self.ticker?.cancel()
            self.ticker = nil
            self.listener?.cancel()
            self.listener = nil
            self.endSession()
        }
    }

    // MARK: listening

    private static func parameters() -> NWParameters {
        let tcp = NWProtocolTCP.Options()
        tcp.noDelay = true
        // A reader that vanished with the Wi-Fi must not hold the one slot for long.
        tcp.enableKeepalive = true
        tcp.keepaliveIdle = 10
        tcp.keepaliveInterval = 5
        tcp.keepaliveCount = 3
        let parameters = NWParameters(tls: nil, tcp: tcp)
        let ws = NWProtocolWebSocket.Options()
        ws.autoReplyPing = true
        parameters.defaultProtocolStack.applicationProtocols.insert(ws, at: 0)
        return parameters
    }

    private func launch(port: NWEndpoint.Port) {
        let listener: NWListener
        do {
            listener = try NWListener(using: Self.parameters(), on: port)
        } catch {
            fail("The server could not start: \(error.localizedDescription).")
            return
        }
        self.listener = listener
        listener.stateUpdateHandler = { [weak self, weak listener] state in
            guard let self, let listener, listener === self.listener else { return }
            switch state {
            case .ready:
                if let bound = listener.port?.rawValue { self.update { $0.listening = .ready(port: bound) } }
            case .failed(let error):
                listener.cancel()
                if let wanted = self.preferredPort, port != .any {
                    self.update { $0.portNote = "Port \(wanted) is busy, so the system chose another." }
                    self.launch(port: .any)
                } else {
                    self.fail("The server could not start: \(error.localizedDescription). Check that Wi-Fi is on and that local network access is allowed for this app in Settings.")
                }
            default: break
            }
        }
        listener.newConnectionHandler = { [weak self] connection in self?.accept(connection) }
        listener.start(queue: queue)
    }

    private func fail(_ why: String) {
        update { $0.listening = .failed(why) }
    }

    // MARK: one reader

    private func accept(_ connection: NWConnection) {
        guard session == nil else { return refuse(connection) }
        let s = Session(connection)
        session = s
        connection.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                guard self.session === s else { return }
                self.update { $0.readerConnected = true; $0.streams = [:] }
                self.sendHello(s)
                self.receive(s)
            case .failed, .cancelled:
                if self.session === s { self.endSession() }
            default: break
            }
        }
        connection.start(queue: queue)
    }

    /// A second reader gets the error as text, then a close: the handshake has to complete first for
    /// anything to reach it.
    private func refuse(_ connection: NWConnection) {
        connection.stateUpdateHandler = { [weak self] state in
            guard let self, case .ready = state else { return }
            self.send(Data(ErrorReply.text("another reader is connected; only one is served at a time").utf8), opcode: .text, on: connection) { _ in
                let close = NWProtocolWebSocket.Metadata(opcode: .close)
                close.closeCode = .protocolCode(.policyViolation)
                connection.send(content: nil, contentContext: NWConnection.ContentContext(identifier: "close", metadata: [close]),
                                isComplete: true, completion: .contentProcessed { _ in connection.cancel() })
            }
        }
        connection.start(queue: queue)
    }

    private func endSession() {
        guard let s = session else { return }
        session = nil
        if !s.started.isEmpty { source.stop(s.started) }
        s.connection.cancel()
        update { $0.readerConnected = false; $0.streams = [:] }
    }

    // MARK: messages

    private func send(_ data: Data, opcode: NWProtocolWebSocket.Opcode, on connection: NWConnection, done: @escaping @Sendable (Bool) -> Void = { _ in }) {
        let meta = NWProtocolWebSocket.Metadata(opcode: opcode)
        connection.send(content: data, contentContext: NWConnection.ContentContext(identifier: "ws", metadata: [meta]), isComplete: true,
                        completion: .contentProcessed { error in done(error == nil) })
    }

    private func sendHello(_ s: Session) {
        let hello = Hello(tNs: PhoneClock.nowNs(), model: device.model, os: device.os, app: device.app, streams: source.streams)
        guard let bytes = try? WireEncoder.encode(.hello(hello)) else { return endSession() }
        send(bytes, opcode: .binary, on: s.connection)
    }

    private func receive(_ s: Session) {
        s.connection.receiveMessage { [weak self] data, context, _, error in
            guard let self, self.session === s else { return }
            if error != nil { return self.endSession() }
            let meta = context?.protocolMetadata(definition: NWProtocolWebSocket.definition) as? NWProtocolWebSocket.Metadata
            switch meta?.opcode {
            case .close?: return self.endSession()
            case .text?: self.control(String(decoding: data ?? Data(), as: UTF8.self), s)
            case .binary?: self.reply(error: "control: expected a text message", s)
            default: break
            }
            self.receive(s)
        }
    }

    private func reply(error what: String, _ s: Session) {
        send(Data(ErrorReply.text(what).utf8), opcode: .text, on: s.connection)
    }

    /// Nothing in a message is applied unless all of it is accepted (WIRE.md, "Control").
    private func control(_ text: String, _ s: Session) {
        let parsed: Control
        do { parsed = try Control.parse(text) } catch { return reply(error: "\(error)", s) }
        switch parsed {
        case .start(let types):
            if let cannot = types.first(where: { source.streams[$0] == nil }) {
                return reply(error: "start: the phone cannot send '\(cannot.rawValue)'", s)
            }
            let new = Set(types).subtracting(s.started)
            for t in new {
                s.seq[t] = 0
                s.outbox.start(t)
                s.window[t] = 0
                s.rates[t] = 0
                s.started.insert(t)
            }
            s.windowStart = PhoneClock.nowNs()
            if !new.isEmpty { source.start(new) }
        case .stop(let types):
            let gone = Set(types).intersection(s.started)
            s.started.subtract(gone)
            for t in gone { s.outbox.stop(t) }
            if !gone.isEmpty { source.stop(gone) }
        }
        publishStreams(s)
    }

    private func emit(_ message: WireMessage) {
        guard let s = session, s.started.contains(message.type) else { return }
        let type = message.type
        let seq = s.seq[type, default: 0]
        s.seq[type] = seq + 1
        var message = message.with(seq: seq)
        if case .status(var status) = message {
            status.streams = measured(s)
            message = .status(status)
        }
        s.outbox.offer(message)
        pump(s)
    }

    /// The source dropped a sample before handing it over: its `seq` is spent here so the gap shows.
    private func sourceDropped(_ type: WireType) {
        guard let s = session, s.started.contains(type) else { return }
        s.seq[type, default: 0] += 1
        s.outbox.noteDropped(type)
    }

    private func pump(_ s: Session) {
        for message in s.outbox.ready() {
            let type = message.type
            guard let bytes = try? WireEncoder.encode(message) else {
                s.outbox.completed(type)
                continue
            }
            s.window[type, default: 0] += 1
            send(bytes, opcode: .binary, on: s.connection) { [weak self] ok in
                guard let self else { return }
                self.queue.async {
                    guard self.session === s else { return }
                    s.outbox.completed(type)
                    if ok { self.pump(s) } else { self.endSession() }
                }
            }
        }
    }

    // MARK: what the screen and `status` say

    private func measured(_ s: Session) -> [WireType: StreamStats] {
        var out: [WireType: StreamStats] = [:]
        for t in s.started where t != .status {
            out[t] = StreamStats(rateHz: s.rates[t] ?? 0, drops: s.outbox.drops[t] ?? 0)
        }
        return out
    }

    private func tick() {
        guard let s = session else { return }
        let now = PhoneClock.nowNs()
        let elapsed = Double(now - s.windowStart) / 1e9
        guard elapsed > 0 else { return }
        for t in s.started { s.rates[t] = ((Double(s.window[t] ?? 0) / elapsed) * 10).rounded() / 10 }
        s.window = [:]
        s.windowStart = now
        publishStreams(s)
    }

    private func publishStreams(_ s: Session) {
        var all = measured(s)
        if s.started.contains(.status) { all[.status] = StreamStats(rateHz: s.rates[.status] ?? 0, drops: s.outbox.drops[.status] ?? 0) }
        update { $0.streams = all }
    }

    private func update(_ change: (inout ServerSnapshot) -> Void) {
        var next = snapshot
        change(&next)
        guard next != snapshot else { return }
        snapshot = next
        onChange(next)
    }
}
