import ARKit
import CoreMotion
import ImageIO
import XCTest
@testable import PhoneSensor

final class ConversionTests: XCTestCase {
    private func floats(_ rows: [[Float]], padding: Int = 8) -> (Data, Int) {
        let bytesPerRow = rows[0].count * 4 + padding
        var d = Data()
        for r in rows {
            r.withUnsafeBytes { d.append(contentsOf: $0) }
            d.append(Data(count: padding))
        }
        return (d, bytesPerRow)
    }

    private func uint16s(_ d: Data) -> [UInt16] {
        stride(from: 0, to: d.count, by: 2).map { UInt16(d[$0]) | UInt16(d[$0 + 1]) << 8 }
    }

    func testDepthMetresBecomeLittleEndianMillimetresAndBadValuesBecomeZero() {
        let (data, bpr) = floats([[0.5, 1.2345, .nan, -1], [0, .infinity, 70, 0.0004], [65.535, 0.001, 5, 300.0 / 1000]])
        let out = data.withUnsafeBytes { Conversions.millimetres(metres: $0.baseAddress!, width: 4, height: 3, bytesPerRow: bpr) }
        XCTAssertEqual(out.count, 4 * 3 * 2)
        XCTAssertEqual(uint16s(out), [500, 1235, 0, 0, 0, 0, 0, 0, 65535, 1, 5000, 300])
        XCTAssertEqual(out[2], UInt8(1235 & 0xFF), "little-endian: low byte first")
        XCTAssertEqual(out[3], UInt8(1235 >> 8))
    }

    func testConfidenceIsPackedTightlyAndClampedToTwo() {
        let padded = Data([0, 1, 2, 3, 9, 9] + [2, 1, 0, 255, 9, 9])
        let out = padded.withUnsafeBytes { Conversions.confidence($0.baseAddress!, width: 4, height: 2, bytesPerRow: 6) }
        XCTAssertEqual([UInt8](out), [0, 1, 2, 2, 2, 1, 0, 2])
        XCTAssertNoThrow(try WireEncoder.encode(.depthConfidence(DepthConfidenceFrame(seq: 0, tNs: 1, width: 4, height: 2, values: out))))
    }

    func testIntrinsicsScaleWithTheImage() {
        let k = CameraIntrinsics(fx: 1500, fy: 1498, cx: 960, cy: 720)
        let c = Conversions.scaled(k, from: (1920, 1440), to: (640, 480))
        XCTAssertEqual([c.fx, c.fy, c.cx, c.cy], [500, 1498.0 / 3, 320, 240], accuracy: 1e-9)
        let d = Conversions.scaled(k, from: (1920, 1440), to: (256, 192))
        XCTAssertEqual([d.fx, d.cx, d.cy], [200, 128, 96], accuracy: 1e-9)
        let same = Conversions.scaled(k, from: (1920, 1440), to: (1920, 1440))
        XCTAssertEqual(same, k)
    }

    func testColourSizeIsTheDefaultWidthKeepingTheAspect() {
        XCTAssertTrue(Conversions.colorSize(for: (1920, 1440)) == (640, 480))
        XCTAssertTrue(Conversions.colorSize(for: (1920, 1080)) == (640, 360))
        XCTAssertTrue(Conversions.colorSize(for: (320, 240)) == (320, 240), "a small image is not enlarged")
        XCTAssertTrue(Conversions.colorSize(for: (0, 0)) == (640, 480))
    }

    func testAccelerationIsTheSpecificForceInMetresPerSecondSquared() {
        let a = Conversions.accelMps2(user: [0.1, 0, 0], gravity: [0, 0, -1])
        XCTAssertEqual(a, [-0.980665, 0, 9.80665], accuracy: 1e-9)
        let faceUp = Conversions.accelMps2(user: [0, 0, 0], gravity: [0, 0, -1])
        XCTAssertEqual(faceUp[2], 9.81, accuracy: 0.01, "a phone at rest face up reads +9.81 on z, the specific force")
        let upright = Conversions.accelMps2(user: [0, 0, 0], gravity: [0, -1, 0])
        XCTAssertEqual(upright[1], 9.81, accuracy: 0.01)
    }

    func testTransformIsColumnMajor() {
        var m = matrix_identity_float4x4
        m.columns.3 = SIMD4<Float>(1, 2, 3, 1)
        m.columns.0.y = 0.5
        let t = Conversions.columnMajor(m)
        XCTAssertEqual(t.count, 16)
        XCTAssertEqual(Array(t[0..<4]), [1, 0.5, 0, 0], "the first column comes first")
        XCTAssertEqual(Array(t[12..<16]), [1, 2, 3, 1], "the translation is the last column")
    }

    func testAnUncalibratedMagnetometerIsNullAndACalibratedOneIsMicrotesla() {
        let f = CMMagneticField(x: 20, y: -5, z: 40)
        XCTAssertNil(MotionSource.magneticField(CMCalibratedMagneticField(field: f, accuracy: .uncalibrated)))
        XCTAssertEqual(MotionSource.magneticField(CMCalibratedMagneticField(field: f, accuracy: .high)), [20, -5, 40])
    }
}

private func XCTAssertEqual(_ a: [Double], _ b: [Double], accuracy: Double, file: StaticString = #filePath, line: UInt = #line) {
    XCTAssertEqual(a.count, b.count, file: file, line: line)
    for (x, y) in zip(a, b) { XCTAssertEqual(x, y, accuracy: accuracy, file: file, line: line) }
}

final class PolicyTests: XCTestCase {
    private func color(_ i: Int) -> WireMessage {
        .color(ColorFrame(seq: i, tNs: i, width: 2, height: 2, intrinsics: CameraIntrinsics(fx: 1, fy: 1, cx: 1, cy: 1), jpeg: Data([0xFF, 0xD8])))
    }
    private func imu(_ i: Int) -> WireMessage {
        .imu(ImuSample(seq: i, tNs: i, accelMps2: [0, 0, 0], gyroRps: [0, 0, 0], magUt: nil, attitudeQ: nil))
    }
    private func depth(_ t: Int) -> WireMessage {
        .depth(DepthFrame(seq: t, tNs: t, width: 1, height: 1, intrinsics: CameraIntrinsics(fx: 1, fy: 1, cx: 0, cy: 0), millimetres: Data([0, 0])))
    }
    private func confidence(_ t: Int) -> WireMessage {
        .depthConfidence(DepthConfidenceFrame(seq: t, tNs: t, width: 1, height: 1, values: Data([2])))
    }

    func testDecimatorTakesFifteenOfSixtyAHalfSecondEitherSideOfJitter() {
        var d = Decimator(hz: 15)
        let step = 16_666_667
        XCTAssertEqual((0..<60).filter { d.take($0 * step + ($0 % 3) * 1_000_000) }.count, 15)
        var slow = Decimator(hz: 15)
        XCTAssertEqual((0..<30).filter { slow.take($0 * 66_666_667 - ($0 % 2) * 2_000_000) }.count, 30, "a 15 Hz stream loses none")
    }

    func testMailboxKeepsTheNewestAndReportsTheDisplaced() {
        var box = Mailbox<Int>()
        XCTAssertFalse(box.put(1))
        XCTAssertTrue(box.put(2))
        XCTAssertEqual(box.take(), 2)
        XCTAssertNil(box.take())
    }

    func testAStalledConnectionKeepsTheNewestColourAndCountsTheRest() {
        var box = Outbox()
        box.start(.color)
        box.offer(color(1))
        XCTAssertEqual(box.ready().map(\.tNs), [1])
        for i in 2...5 { box.offer(color(i)) }
        XCTAssertEqual(box.ready().map(\.tNs), [], "one send per type is in flight")
        XCTAssertEqual(box.drops[.color], 3)
        box.completed(.color)
        XCTAssertEqual(box.ready().map(\.tNs), [5], "the newest, not the oldest")
    }

    func testTheImuRingDropsTheOldestWhenFull() {
        var box = Outbox()
        box.start(.imu)
        for i in 0..<(Outbox.imuRing + 44) { box.offer(imu(i)) }
        XCTAssertEqual(box.drops[.imu], 44)
        XCTAssertEqual(box.ready().map(\.tNs), [44], "the 44 oldest are gone, the rest are in order")
        box.completed(.imu)
        XCTAssertEqual(box.ready().map(\.tNs), [45])
    }

    func testDepthAndItsConfidenceGoOrAreDroppedTogether() {
        var box = Outbox()
        box.start(.depth); box.start(.depthConfidence)
        box.offer(depth(1)); box.offer(confidence(1))
        XCTAssertEqual(box.ready().map(\.type), [.depth, .depthConfidence])
        box.offer(depth(2)); box.offer(confidence(2))
        box.offer(depth(3))
        XCTAssertEqual(box.drops[.depth], 1)
        XCTAssertEqual(box.drops[.depthConfidence], 1, "the confidence of the dropped depth went with it")
        box.offer(confidence(3))
        box.completed(.depth); box.completed(.depthConfidence)
        XCTAssertEqual(box.ready().map(\.tNs), [3, 3])
    }

    func testAConfidenceWaitsForItsDepth() {
        var box = Outbox()
        box.start(.depth); box.start(.depthConfidence)
        box.offer(depth(1)); box.offer(confidence(1))
        _ = box.ready()
        box.offer(depth(2)); box.offer(confidence(2))
        box.completed(.depthConfidence)
        XCTAssertEqual(box.ready().map(\.type), [], "confidence 2 went ahead of depth 2")
        box.completed(.depth)
        XCTAssertEqual(box.ready().map(\.type), [.depth, .depthConfidence])
    }

    func testASourceDropIsCountedOnlyForAStartedType() {
        var box = Outbox()
        box.start(.color)
        box.noteDropped(.color)
        box.noteDropped(.imu)
        XCTAssertEqual(box.drops[.color], 1)
        XCTAssertNil(box.drops[.imu])
    }

    func testOfferingToAStalledConnectionIsFastAndBounded() {
        var box = Outbox()
        for t in WireType.startable { box.start(t) }
        let started = Date()
        for i in 0..<20_000 { box.offer(imu(i)); box.offer(color(i)); box.offer(depth(i)); box.offer(confidence(i)) }
        XCTAssertLessThan(Date().timeIntervalSince(started), 3, "the producer would stall ARKit's delegate")
        var queued = 0
        while true {
            let batch = box.ready()
            if batch.isEmpty { break }
            queued += batch.count
            for m in batch { box.completed(m.type) }
        }
        XCTAssertLessThanOrEqual(queued, Outbox.imuRing + 3)
    }
}

final class TrackingTests: XCTestCase {
    func testARKitStatesMapToTheThreeOfTheWire() {
        XCTAssertTrue(TrackingMap.state(.normal) == (.normal, nil))
        XCTAssertTrue(TrackingMap.state(.notAvailable) == (.notAvailable, nil))
        let reasons: [(ARCamera.TrackingState.Reason, String)] = [
            (.initializing, "initializing"), (.excessiveMotion, "excessive_motion"),
            (.insufficientFeatures, "insufficient_features"), (.relocalizing, "relocalizing"),
        ]
        for (reason, name) in reasons {
            XCTAssertTrue(TrackingMap.state(.limited(reason)) == (.limited, name), name)
        }
    }

    func testEveryStateGoesOutOnAPoseAndDecodesBack() throws {
        let identity = Conversions.columnMajor(matrix_identity_float4x4)
        for state in [ARCamera.TrackingState.normal, .notAvailable, .limited(.excessiveMotion)] {
            let (tracking, reason) = TrackingMap.state(state)
            let bytes = try WireEncoder.encode(.pose(PoseSample(seq: 0, tNs: 1, transform: identity, tracking: tracking, reason: reason)))
            guard case .pose(let back) = try WireDecoder.decode(bytes) else { return XCTFail("not a pose") }
            XCTAssertEqual(back.tracking, tracking)
            XCTAssertEqual(back.reason, reason)
        }
    }

    func testARKitErrorsNameTheCauseAndTheFix() {
        XCTAssertTrue(CaptureErrors.message(for: .cameraUnauthorized).contains("Settings"))
        XCTAssertTrue(CaptureErrors.message(for: .sensorUnavailable).contains("Close other apps"))
        XCTAssertTrue(CaptureErrors.message(for: NSError(domain: "x", code: 1)).contains("stopped"))
    }

    func testTheWordsForEachState() {
        XCTAssertEqual(TrackingWords.text(.normal, reason: nil, phase: .running), "Normal")
        XCTAssertEqual(TrackingWords.text(.limited, reason: "excessive_motion", phase: .running), "Limited: moving too fast")
        XCTAssertEqual(TrackingWords.text(.notAvailable, reason: nil, phase: .off), "Camera off")
        XCTAssertTrue(TrackingWords.text(.notAvailable, reason: nil, phase: .interrupted).hasPrefix("Interrupted"))
    }
}

final class JPEGTests: XCTestCase {
    func testAColourFrameBecomesAJPEGOfTheAskedSize() throws {
        var buffer: CVPixelBuffer?
        let attrs = [kCVPixelBufferIOSurfacePropertiesKey as String: [String: Any]()] as CFDictionary
        XCTAssertEqual(CVPixelBufferCreate(nil, 1920, 1440, kCVPixelFormatType_32BGRA, attrs, &buffer), kCVReturnSuccess)
        let b = try XCTUnwrap(buffer)
        CVPixelBufferLockBaseAddress(b, [])
        let base = CVPixelBufferGetBaseAddress(b)!.assumingMemoryBound(to: UInt8.self)
        let bpr = CVPixelBufferGetBytesPerRow(b)
        for y in 0..<1440 { for x in 0..<1920 {
            let i = y * bpr + x * 4
            base[i] = UInt8(x % 256); base[i + 1] = UInt8(y % 256); base[i + 2] = 128; base[i + 3] = 255
        } }
        CVPixelBufferUnlockBaseAddress(b, [])
        let jpeg = try XCTUnwrap(JPEGEncoder().encode(b, width: 640, height: 480))
        XCTAssertEqual([UInt8](jpeg.prefix(2)), [0xFF, 0xD8])
        let source = try XCTUnwrap(CGImageSourceCreateWithData(jpeg as CFData, nil))
        let props = try XCTUnwrap(CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any])
        XCTAssertEqual(props[kCGImagePropertyPixelWidth] as? Int, 640)
        XCTAssertEqual(props[kCGImagePropertyPixelHeight] as? Int, 480)
        XCTAssertLessThan(jpeg.count, 640 * 480, "a quality 0.7 JPEG of a gradient is far under the raw size")
    }
}
