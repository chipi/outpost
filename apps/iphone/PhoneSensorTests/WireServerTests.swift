import Network
import XCTest
@testable import PhoneSensor

/// A source the test drives by hand.
private final class FakeSource: SampleSource, @unchecked Sendable {
    let streams: [WireType: StreamInfo]
    private let lock = NSLock()
    private var emitter: (@Sendable (WireMessage) -> Void)?
    private var _started: Set<WireType> = []

    init(_ streams: [WireType: StreamInfo]) { self.streams = streams }

    var started: Set<WireType> { lock.withLock { _started } }
    func attach(_ emit: @escaping @Sendable (WireMessage) -> Void) { lock.withLock { emitter = emit } }
    func start(_ types: Set<WireType>) { lock.withLock { _started.formUnion(types) } }
    func stop(_ types: Set<WireType>) { lock.withLock { _started.subtract(types) } }
    func emit(_ m: WireMessage) { let e = lock.withLock { emitter }; e?(m) }
}

private enum ReaderError: Error { case nothing(String) }

private let k = CameraIntrinsics(fx: 5, fy: 5, cx: 2, cy: 1.5)
private let jpeg = Data([0xFF, 0xD8, 0xFF, 0xD9])
private func color(_ t: Int = 1) -> WireMessage { .color(ColorFrame(seq: 0, tNs: t, width: 4, height: 3, intrinsics: k, jpeg: jpeg)) }
private func status() -> WireMessage {
    .status(StatusSample(seq: 0, tNs: 5, thermal: .nominal, battery: nil, charging: nil, cpuPct: 1, streams: [:], tracking: .normal, reason: nil))
}

private let sourceStreams: [WireType: StreamInfo] = [
    .color: StreamInfo(hz: 15, width: 4, height: 3), .imu: StreamInfo(hz: 100), .status: StreamInfo(hz: 1),
]

private final class Box<T: Sendable>: @unchecked Sendable {
    private let lock = NSLock()
    private var value: T
    init(_ v: T) { value = v }
    var get: T { lock.withLock { value } }
    func set(_ v: T) { lock.withLock { value = v } }
}

/// A real server on a loopback port.
private final class RunningServer {
    let server: WireServer
    let snapshot = Box(ServerSnapshot())

    init(source: SampleSource, preferredPort: UInt16? = nil) {
        let box = snapshot
        server = WireServer(source: source, device: DeviceInfo(model: "iPhoneTest", os: "1", app: "0.0"), onChange: { box.set($0) })
        server.start(preferredPort: preferredPort)
    }

    deinit { server.stop() }

    func port() async throws -> UInt16 {
        for _ in 0..<250 {
            if case .ready(let p) = snapshot.get.listening { return p }
            try await Task.sleep(nanoseconds: 20_000_000)
        }
        throw ReaderError.nothing("the server did not start: \(snapshot.get.listening)")
    }
}

/// A reader: a WebSocket client whose messages are collected as they arrive.
private final class Reader: @unchecked Sendable {
    private let task: URLSessionWebSocketTask
    private let inbox = Box<[URLSessionWebSocketTask.Message]>([])

    init(port: UInt16) {
        task = URLSession(configuration: .ephemeral).webSocketTask(with: URL(string: "ws://127.0.0.1:\(port)")!)
        task.resume()
        let inbox = inbox, task = task
        Task.detached {
            while let m = try? await task.receive() { inbox.set(inbox.get + [m]) }
        }
    }

    deinit { task.cancel(with: .goingAway, reason: nil) }

    func next(timeout: TimeInterval = 3) async -> URLSessionWebSocketTask.Message? {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            var all = inbox.get
            if !all.isEmpty { let first = all.removeFirst(); inbox.set(all); return first }
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        return nil
    }

    func nextWire(timeout: TimeInterval = 3) async throws -> WireMessage {
        guard case .data(let d)? = await next(timeout: timeout) else { throw ReaderError.nothing("no binary message") }
        return try WireDecoder.decode(d)
    }

    func nextText(timeout: TimeInterval = 3) async -> String? {
        if case .string(let s)? = await next(timeout: timeout) { return s }
        return nil
    }

    func send(_ text: String) async throws { try await task.send(.string(text)) }
    func send(_ data: Data) async throws { try await task.send(.data(data)) }
}

final class WireServerTests: XCTestCase, @unchecked Sendable {
    /// A server stops when it is released, so a test that drops its handle would lose it mid-test.
    private nonisolated(unsafe) var running: [RunningServer] = []

    override func tearDown() { running = [] }

    private func connect(_ source: FakeSource = FakeSource(sourceStreams)) async throws -> (RunningServer, FakeSource, Reader) {
        let server = RunningServer(source: source)
        running.append(server)
        let reader = Reader(port: try await server.port())
        return (server, source, reader)
    }

    private func waitFor(_ what: String, _ condition: () -> Bool) async throws {
        for _ in 0..<250 { if condition() { return }; try await Task.sleep(nanoseconds: 20_000_000) }
        XCTFail("timed out waiting for \(what)")
    }

    func testHelloComesFirstAndNothingElseUntilAStart() async throws {
        let (_, source, reader) = try await connect()
        guard case .hello(let hello) = try await reader.nextWire() else { return XCTFail("not a hello") }
        XCTAssertEqual(hello.seq, 0)
        XCTAssertEqual(hello.platform, "ios")
        XCTAssertEqual(hello.streams, sourceStreams)
        source.emit(color())
        let silent = await reader.next(timeout: 0.4)
        XCTAssertNil(silent, "a type nobody started was sent")
        XCTAssertEqual(source.started, [])
    }

    func testUnknownTypeIsAnErrorAndNothingIsApplied() async throws {
        let (_, source, reader) = try await connect()
        _ = try await reader.nextWire()
        try await reader.send(#"{"start": ["color", "gps"]}"#)
        let reply = await reader.nextText()
        XCTAssertEqual(reply, #"{"error": "start: unknown type 'gps'"}"#)
        XCTAssertEqual(source.started, [], "part of a refused message was applied")
    }

    func testATypeThePhoneCannotSendIsAnError() async throws {
        let (_, source, reader) = try await connect()
        _ = try await reader.nextWire()
        try await reader.send(#"{"start": ["color", "depth"]}"#)
        let reply = await reader.nextText()
        XCTAssertEqual(reply, #"{"error": "start: the phone cannot send 'depth'"}"#)
        XCTAssertEqual(source.started, [])
    }

    func testMalformedAndBinaryControlAreErrors() async throws {
        let (_, _, reader) = try await connect()
        _ = try await reader.nextWire()
        try await reader.send("not json")
        let notJSON = await reader.nextText()
        XCTAssertTrue(notJSON?.hasPrefix(#"{"error": "control: not JSON"#) == true, notJSON ?? "nil")
        try await reader.send(#"{"go": []}"#)
        let wrongVerb = await reader.nextText()
        XCTAssertTrue(wrongVerb?.contains("expected one of start or stop") == true, wrongVerb ?? "nil")
        try await reader.send(Data([1, 2, 3]))
        let binary = await reader.nextText()
        XCTAssertEqual(binary, #"{"error": "control: expected a text message"}"#)
    }

    func testStartSendsSamplesWithSeqFromZeroAndStopRestartsTheCount() async throws {
        let (_, source, reader) = try await connect()
        _ = try await reader.nextWire()
        try await reader.send(Control.start([.color]).text)
        try await waitFor("the start") { source.started == [.color] }
        source.emit(color(1))
        guard case .color(let a) = try await reader.nextWire() else { return XCTFail("not colour") }
        source.emit(color(2))
        guard case .color(let b) = try await reader.nextWire() else { return XCTFail("not colour") }
        XCTAssertEqual([a.seq, b.seq], [0, 1])
        XCTAssertEqual(a.jpeg, jpeg)
        try await reader.send(Control.stop([.color]).text)
        try await waitFor("the stop") { source.started.isEmpty }
        source.emit(color(3))
        let silent = await reader.next(timeout: 0.3)
        XCTAssertNil(silent, "a stopped type was sent")
        try await reader.send(Control.start([.color]).text)
        try await waitFor("the restart") { source.started == [.color] }
        source.emit(color(4))
        guard case .color(let c) = try await reader.nextWire() else { return XCTFail("not colour") }
        XCTAssertEqual(c.seq, 0, "seq restarts at 0 when a type is started again")
    }

    func testASampleThatFindsTheSendUnfinishedIsDroppedAndCounted() async throws {
        let (server, source, reader) = try await connect()
        _ = try await reader.nextWire()
        try await reader.send(Control.start([.color]).text)
        try await waitFor("the start") { source.started == [.color] }
        for t in 0..<200 { source.emit(color(t)) }
        var seqs: [Int] = []
        var last = -1
        while case .color(let c)? = try? await reader.nextWire(timeout: 0.5) { seqs.append(c.seq); last = c.tNs }
        XCTAssertFalse(seqs.isEmpty)
        XCTAssertEqual(last, 199, "the newest frame is the one kept, not the oldest")
        XCTAssertEqual(seqs, seqs.sorted(), "seq went backwards")
        XCTAssertEqual(seqs.first, 0)
        // the screen's numbers are published once a second
        try await waitFor("the drops on the snapshot") { (server.snapshot.get.streams[.color]?.drops ?? 0) == 200 - seqs.count }
    }

    func testOnlyTheStartedTypeIsSent() async throws {
        let (_, source, reader) = try await connect()
        _ = try await reader.nextWire()
        try await reader.send(Control.start([.imu]).text)
        try await waitFor("the start") { source.started == [.imu] }
        source.emit(color())
        let silent = await reader.next(timeout: 0.3)
        XCTAssertNil(silent, "colour was sent though only imu was started")
    }

    func testASecondReaderIsRefusedWithAnErrorAndTheFirstKeepsItsSlot() async throws {
        let (server, source, first) = try await connect()
        _ = try await first.nextWire()
        let second = Reader(port: try await server.port())
        let reply = await second.nextText()
        XCTAssertEqual(reply?.hasPrefix(#"{"error": "another reader is connected"#), true, reply ?? "nil")
        try await first.send(Control.start([.color]).text)
        try await waitFor("the first reader's start") { source.started == [.color] }
        source.emit(color())
        guard case .color = try await first.nextWire() else { return XCTFail("the first reader lost its stream") }
    }

    func testStatusCarriesWhatTheServerMeasured() async throws {
        let (_, source, reader) = try await connect()
        _ = try await reader.nextWire()
        try await reader.send(Control.start([.color, .status]).text)
        try await waitFor("the start") { source.started == [.color, .status] }
        source.emit(color())
        source.emit(status())
        var got: StatusSample?
        for _ in 0..<2 { if case .status(let s) = try await reader.nextWire() { got = s } }
        let s = try XCTUnwrap(got, "no status")
        XCTAssertEqual(s.seq, 0)
        XCTAssertEqual(Set(s.streams.keys), [.color], "status lists started sample types only")
        XCTAssertEqual(s.streams[.color]?.drops, 0)
    }

    func testALostReaderStopsTheSourceAndTheNextOneGetsAFreshHello() async throws {
        let source = FakeSource(sourceStreams)
        let server = RunningServer(source: source)
        running.append(server)
        let port = try await server.port()
        var first: Reader? = Reader(port: port)
        _ = try await first!.nextWire()
        try await first!.send(Control.start([.imu]).text)
        try await waitFor("the start") { source.started == [.imu] }
        first = nil
        try await waitFor("the source to stop") { source.started.isEmpty }
        try await waitFor("the slot to free") { !server.snapshot.get.readerConnected }
        let next = Reader(port: port)
        guard case .hello = try await next.nextWire() else { return XCTFail("no hello for the next reader") }
        XCTAssertEqual(source.started, [])
    }

    func testABusyPortFallsBackToAnotherAndSaysSo() async throws {
        let a = RunningServer(source: FakeSource([:]))
        running.append(a)
        let busy = try await a.port()
        let b = RunningServer(source: FakeSource([:]), preferredPort: busy)
        running.append(b)
        let port = try await b.port()
        XCTAssertNotEqual(port, busy)
        XCTAssertNotNil(b.snapshot.get.portNote)
    }

    func testTheSnapshotShowsTheReaderAndTheStartedStreams() async throws {
        let (server, source, reader) = try await connect()
        _ = try await reader.nextWire()
        try await waitFor("the reader") { server.snapshot.get.readerConnected }
        try await reader.send(Control.start([.color]).text)
        try await waitFor("the start") { source.started == [.color] && server.snapshot.get.streams[.color] != nil }
    }

    #if targetEnvironment(simulator)
    func testTheDeviceSourceInTheSimulatorOffersOnlyStatusAndSaysWhy() async throws {
        let status = StatusModel(system: LiveSystem(batteryBox: BatteryBox()))
        let source = DeviceSource(status: status)
        XCTAssertEqual(Set(source.streams.keys), [.status], "the simulator has no ARKit and no motion hardware")
        guard case .unavailable(let why) = status.fields().capture.phase else { return XCTFail("the screen is not told") }
        XCTAssertTrue(why.contains("simulator"), why)
        let server = RunningServer(source: source)
        running.append(server)
        let reader = Reader(port: try await server.port())
        guard case .hello(let hello) = try await reader.nextWire() else { return XCTFail("no hello") }
        XCTAssertEqual(Set(hello.streams.keys), [.status])
        try await reader.send(Control.start([.color]).text)
        let reply = await reader.nextText()
        XCTAssertEqual(reply, #"{"error": "start: the phone cannot send 'color'"}"#)
        try await reader.send(Control.start([.status]).text)
        guard case .status(let s) = try await reader.nextWire(timeout: 5) else { return XCTFail("no status") }
        XCTAssertEqual(s.seq, 0)
        XCTAssertEqual(s.tracking, .notAvailable)
        XCTAssertGreaterThanOrEqual(s.cpuPct, 0)
        XCTAssertEqual(s.streams[.status], nil)
    }

    func testTheSyntheticSourceSpeaksTheWholeWire() async throws {
        let source = SyntheticSource()
        let server = RunningServer(source: source)
        running.append(server)
        let reader = Reader(port: try await server.port())
        guard case .hello(let hello) = try await reader.nextWire() else { return XCTFail("no hello") }
        XCTAssertEqual(Set(hello.streams.keys), Set(WireType.startable))
        try await reader.send(Control.start(WireType.startable).text)
        var seen: Set<WireType> = []
        for _ in 0..<400 where seen.count < WireType.startable.count {
            seen.insert(try await reader.nextWire(timeout: 5).type)
        }
        XCTAssertEqual(seen, Set(WireType.startable))
    }
    #endif
}
