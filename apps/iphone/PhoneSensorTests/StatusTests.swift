import XCTest
@testable import PhoneSensor

private final class FakeSystem: SystemReading, @unchecked Sendable {
    private let lock = NSLock()
    private var _thermal = Thermal.nominal
    private var _cpu = 0.0
    private var _battery: (level: Double?, charging: Bool?) = (0.73, false)
    var thermalValue: Thermal { get { lock.withLock { _thermal } } set { lock.withLock { _thermal = newValue } } }
    var cpuValue: Double { get { lock.withLock { _cpu } } set { lock.withLock { _cpu = newValue } } }
    var batteryValue: (level: Double?, charging: Bool?) { get { lock.withLock { _battery } } set { lock.withLock { _battery = newValue } } }
    func thermal() -> Thermal { thermalValue }
    func cpuSeconds() -> Double { cpuValue }
    func battery() -> (level: Double?, charging: Bool?) { batteryValue }
}

private final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var t = 100.0
    var now: Double { lock.withLock { t } }
    func advance(_ s: Double) { lock.withLock { t += s } }
}

final class StatusModelTests: XCTestCase {
    private func model() -> (StatusModel, FakeSystem, Clock) {
        let system = FakeSystem(), clock = Clock()
        return (StatusModel(system: system, wall: { clock.now }), system, clock)
    }

    func testTheFieldsAreWhatTheSystemSaysAndWhatTheServerAndCameraReported() {
        let (m, system, clock) = model()
        system.thermalValue = .serious
        system.batteryValue = (0.4, true)
        m.setStreams([.color: StreamStats(rateHz: 14.9, drops: 3)])
        m.setCapture(CaptureState(phase: .running, tracking: .limited, reason: "excessive_motion"))
        _ = m.fields()
        clock.advance(1); system.cpuValue = 0.5
        let f = m.fields()
        XCTAssertEqual(f.thermal, .serious)
        XCTAssertEqual(f.battery, 0.4)
        XCTAssertEqual(f.charging, true)
        XCTAssertEqual(f.cpuPct, 50, accuracy: 1e-9)
        XCTAssertEqual(f.streams[.color], StreamStats(rateHz: 14.9, drops: 3))
        XCTAssertEqual(f.capture.tracking, .limited)
    }

    func testTheWireStatusCarriesTheSameFieldsAndRoundTrips() throws {
        let (m, system, clock) = model()
        system.batteryValue = (nil, nil)
        m.setCapture(CaptureState(phase: .running, tracking: .limited, reason: "relocalizing"))
        _ = m.fields()
        clock.advance(1); system.cpuValue = 2.0
        let sample = m.wireSample(tNs: 5)
        XCTAssertEqual(sample.cpuPct, 200, accuracy: 1e-9, "two cores busy is 200")
        XCTAssertNil(sample.battery)
        XCTAssertNil(sample.charging)
        XCTAssertEqual(sample.tracking, .limited)
        XCTAssertEqual(sample.reason, "relocalizing")
        guard case .status(let back) = try WireDecoder.decode(try WireEncoder.encode(.status(sample))) else { return XCTFail("not a status") }
        XCTAssertEqual(back, sample)
    }

    func testCPUIsMeasuredNoMoreOftenThanTwiceASecond() {
        let (m, system, clock) = model()
        _ = m.fields()
        clock.advance(1); system.cpuValue = 1
        XCTAssertEqual(m.fields().cpuPct, 100, accuracy: 1e-9)
        clock.advance(0.2); system.cpuValue = 5
        XCTAssertEqual(m.fields().cpuPct, 100, accuracy: 1e-9, "a second reader 0.2 s later reused the figure")
        clock.advance(0.8)
        XCTAssertEqual(m.fields().cpuPct, 400, accuracy: 1e-9, "and the next real interval covers the whole second")
    }

    func testTheEncoderOutputForAStatusHasEveryFieldOfWIREmd() throws {
        let s = StatusSample(seq: 2, tNs: 9, thermal: .fair, battery: 0.5, charging: true, cpuPct: 12.5,
                             streams: [.color: StreamStats(rateHz: 15, drops: 1), .imu: StreamStats(rateHz: 99.5, drops: 0)],
                             tracking: .normal, reason: nil)
        let bytes = try WireEncoder.encode(.status(s))
        let n = Int(bytes[0]) << 24 | Int(bytes[1]) << 16 | Int(bytes[2]) << 8 | Int(bytes[3])
        let header = try XCTUnwrap(JSONSerialization.jsonObject(with: bytes[4..<(4 + n)]) as? [String: Any])
        XCTAssertEqual(Set(header.keys), ["type", "seq", "t_ns", "thermal", "battery", "charging", "cpu_pct", "streams", "tracking", "reason"])
        XCTAssertEqual(header["thermal"] as? String, "fair")
        XCTAssertEqual(Set((header["streams"] as? [String: Any]).map { Array($0.keys) } ?? []), ["color", "imu"])
        XCTAssertEqual(bytes.count, 4 + n, "status has no payload")
    }
}

final class ReaderShapeTests: XCTestCase {
    func testThermalNamesAreTheFourOfIOS() {
        XCTAssertEqual(Thermal(.nominal), .nominal)
        XCTAssertEqual(Thermal(.fair), .fair)
        XCTAssertEqual(Thermal(.serious), .serious)
        XCTAssertEqual(Thermal(.critical), .critical)
        XCTAssertTrue(Thermal.allowed.contains(Thermal(ProcessInfo.processInfo.thermalState)))
    }

    func testBatteryUnknownIsNullNotZero() {
        XCTAssertNil(BatteryMap.level(-1))
        XCTAssertEqual(BatteryMap.level(0.73), Double(Float(0.73)))
        XCTAssertEqual(BatteryMap.level(0), 0)
        XCTAssertNil(BatteryMap.charging(.unknown))
        XCTAssertEqual(BatteryMap.charging(.charging), true)
        XCTAssertEqual(BatteryMap.charging(.full), true)
        XCTAssertEqual(BatteryMap.charging(.unplugged), false)
    }

    func testCPUMeterIsPercentOfOneCoreSummedOverCores() {
        var meter = CPUMeter()
        XCTAssertEqual(meter.percent(cpu: 3, wall: 10), 0, "no interval yet")
        XCTAssertEqual(meter.percent(cpu: 5, wall: 11), 200, accuracy: 1e-9)
        XCTAssertEqual(meter.percent(cpu: 5, wall: 12), 0, accuracy: 1e-9)
    }

    func testTheProcessCPUClockIsPositiveAndGrowsWithWork() {
        let before = ProcessCPU.seconds()
        XCTAssertGreaterThan(before, 0)
        var x = 0.0
        let end = Date().addingTimeInterval(0.1)
        while Date() < end { x += 1 }
        XCTAssertGreaterThan(x, 0)
        XCTAssertGreaterThan(ProcessCPU.seconds(), before + 0.05)
    }

    func testTheLiveSystemReadsAShapeTheWireAccepts() throws {
        let live = LiveSystem(batteryBox: BatteryBox())
        let b = live.battery()
        XCTAssertNil(b.level)
        let m = StatusModel(system: live)
        let s = m.wireSample(tNs: 1)
        XCTAssertGreaterThanOrEqual(s.cpuPct, 0)
        XCTAssertNoThrow(try WireEncoder.encode(.status(s)))
    }
}

private extension Thermal { static let allowed: Set<Thermal> = [.nominal, .fair, .serious, .critical] }

final class ScreenTextTests: XCTestCase {
    func testAStartedStreamIsLiveStaleFailedOrInterruptedNeverLiveWhenNothingIsSent() {
        let running = CaptureState(phase: .running)
        XCTAssertEqual(ScreenText.stream(.color, stats: nil, capture: running), "Off")
        XCTAssertEqual(ScreenText.stream(.color, stats: StreamStats(rateHz: 14.96, drops: 2), capture: running), "Live, 15.0 Hz, 2 dropped")
        XCTAssertEqual(ScreenText.stream(.color, stats: StreamStats(rateHz: 0, drops: 0), capture: running), "Waiting, no samples sent yet")
        XCTAssertTrue(ScreenText.stream(.depth, stats: StreamStats(rateHz: 9, drops: 0), capture: CaptureState(phase: .interrupted)).hasPrefix("Interrupted"))
        XCTAssertTrue(ScreenText.stream(.pose, stats: StreamStats(rateHz: 9, drops: 0), capture: CaptureState(phase: .failed("x"))).hasPrefix("Failed"))
        XCTAssertEqual(ScreenText.stream(.imu, stats: StreamStats(rateHz: 99, drops: 0), capture: CaptureState(phase: .interrupted)), "Live, 99.0 Hz, 0 dropped",
                       "the IMU does not need the camera")
    }

    func testThermalBatteryAndCPUWords() {
        XCTAssertEqual(ScreenText.thermal(.nominal), "Nominal")
        XCTAssertTrue(ScreenText.thermal(.serious).hasPrefix("Serious"))
        XCTAssertEqual(ScreenText.battery(0.734, charging: true), "73 percent, charging")
        XCTAssertEqual(ScreenText.battery(nil, charging: nil), "Unknown")
        XCTAssertEqual(ScreenText.cpu(142.4), "142 percent of one core")
    }

    func testProblemsNameWhatToDo() {
        let p = ScreenText.problems(capture: CaptureState(phase: .failed("The camera is refused. Allow Camera in Settings.")), background: "went to the background")
        XCTAssertEqual(p.count, 2)
        XCTAssertTrue(ScreenText.problems(capture: CaptureState(phase: .running), background: nil).isEmpty)
    }

    func testTheScreenStaysAwakeOnlyWhileAReaderHasASampleStream() {
        var s = ServerSnapshot()
        XCTAssertFalse(KeepAwake.wanted(s))
        s.readerConnected = true
        XCTAssertFalse(KeepAwake.wanted(s), "connected but nothing started")
        s.streams = [.status: StreamStats(rateHz: 1, drops: 0)]
        XCTAssertFalse(KeepAwake.wanted(s), "status alone is not streaming")
        s.streams[.imu] = StreamStats(rateHz: 100, drops: 0)
        XCTAssertTrue(KeepAwake.wanted(s))
        s.readerConnected = false
        XCTAssertFalse(KeepAwake.wanted(s))
    }
}
