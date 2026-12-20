import XCTest
@testable import PhoneSensor

/// The Swift encoder against `apps/phone/golden/` (RFC-0047 P-2): the files the Python codec made.
/// Payloads must match byte for byte; headers by decoded value, since Python writes `1` where a
/// Swift Double prints `1.0` (the pose's matrix). Every other header happens to match byte for byte
/// too, and `testHeadersMatchByteForByteExceptThePose` holds that.
final class GoldenTests: XCTestCase {
    private func golden(_ name: String) throws -> Data {
        let dir = try XCTUnwrap(Bundle(for: GoldenTests.self).url(forResource: "golden", withExtension: nil), "golden/ is not in the test bundle")
        return try Data(contentsOf: dir.appendingPathComponent(name))
    }

    private func split(_ message: Data) -> (header: Data, payload: Data) {
        let bytes = [UInt8](message)
        let n = bytes[0..<4].reduce(0) { $0 << 8 | Int($1) }
        return (Data(bytes[4..<4 + n]), Data(bytes[(4 + n)...]))
    }

    private func json(_ data: Data) throws -> NSDictionary {
        try XCTUnwrap(try JSONSerialization.jsonObject(with: data) as? NSDictionary)
    }

    private func le(_ values: [UInt16]) -> Data { Data(values.flatMap { [UInt8($0 & 255), UInt8($0 >> 8)] }) }

    private let k = CameraIntrinsics(fx: 5.0, fy: 5.0, cx: 2.0, cy: 1.5)

    /// The samples the index describes, with the values of `libs/sensor/tests/phone_golden.py`.
    private func samples() throws -> [(file: String, message: WireMessage)] {
        let jpeg = split(try golden("color.bin")).payload  // held as bytes by the generator; read back, not re-made
        return [
            ("hello.bin", .hello(Hello(seq: 0, tNs: 1_000_000_000, model: "iPhone16,1", os: "18.2", app: "0.1.0", streams: [
                .color: StreamInfo(hz: 15, width: 640, height: 480),
                .depth: StreamInfo(hz: 30, width: 256, height: 192),
                .depthConfidence: StreamInfo(hz: 30, width: 256, height: 192),
                .imu: StreamInfo(hz: 100), .pose: StreamInfo(hz: 60), .status: StreamInfo(hz: 1),
            ]))),
            ("color.bin", .color(ColorFrame(seq: 1, tNs: 1_033_000_000, width: 4, height: 3, intrinsics: k, jpeg: jpeg))),
            ("depth.bin", .depth(DepthFrame(seq: 1, tNs: 1_033_000_001, width: 4, height: 3, intrinsics: k,
                                            millimetres: le([500, 510, 520, 0, 1000, 1010, 1020, 65535, 2000, 2010, 2020, 4])))),
            ("depth_confidence.bin", .depthConfidence(DepthConfidenceFrame(seq: 1, tNs: 1_033_000_001, width: 4, height: 3,
                                                                           values: Data([0, 1, 2, 2, 1, 0, 0, 1, 2, 2, 1, 0])))),
            ("imu.bin", .imu(ImuSample(seq: 1, tNs: 1_010_000_000, accelMps2: [0.5, -9.75, 0.25], gyroRps: [0.0, 0.125, -0.5],
                                       magUt: [20.5, 5.0, -40.25], attitudeQ: [0.0, 0.0, 0.5, 0.875]))),
            ("pose.bin", .pose(PoseSample(seq: 1, tNs: 1_016_000_000, transform: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.25, -0.5, 1.5, 1],
                                          tracking: .limited, reason: "excessive_motion"))),
            ("status.bin", .status(StatusSample(seq: 1, tNs: 2_000_000_000, thermal: .fair, battery: 0.75, charging: false, cpuPct: 142.5, streams: [
                .color: StreamStats(rateHz: 14.5, drops: 3), .depth: StreamStats(rateHz: 30.0, drops: 0), .imu: StreamStats(rateHz: 100.0, drops: 12),
            ], tracking: .limited, reason: "excessive_motion"))),
        ]
    }

    func testEncoderMatchesEveryGoldenFile() throws {
        for (file, message) in try samples() {
            let want = try golden(file), got = try WireEncoder.encode(message)
            let (wantHeader, wantPayload) = split(want), (gotHeader, gotPayload) = split(got)
            XCTAssertEqual(gotPayload, wantPayload, "\(file): payload")
            XCTAssertEqual(try json(gotHeader), try json(wantHeader), "\(file): header")
            XCTAssertEqual(got.prefix(4).reduce(0) { $0 << 8 | Int($1) }, gotHeader.count, "\(file): length prefix")
        }
    }

    func testHeadersMatchByteForByteExceptThePose() throws {
        for (file, message) in try samples() where file != "pose.bin" {
            XCTAssertEqual(try WireEncoder.encode(message), try golden(file), file)
        }
    }

    func testDecoderReadsEveryGoldenFileToTheSample() throws {
        for (file, message) in try samples() {
            XCTAssertEqual(try WireDecoder.decode(try golden(file)), message, file)
        }
    }

    func testEncodeOfDecodeIsStable() throws {
        for (file, _) in try samples() {
            let decoded = try WireDecoder.decode(try golden(file))
            let again = try WireDecoder.decode(try WireEncoder.encode(decoded))
            XCTAssertEqual(again, decoded, file)
        }
    }

    func testIndexListsTheFilesTheseTestsCover() throws {
        let index = try json(try golden("index.json"))
        let files = (index["files"] as! [[String: Any]]).compactMap { $0["file"] as? String }.filter { $0.hasSuffix(".bin") }
        XCTAssertEqual(Set(files), Set(try samples().map(\.file)))
        XCTAssertEqual(index["wire"] as? Int, Wire.version)
    }

    func testIndexHeadersAgreeWithTheFiles() throws {
        let index = try json(try golden("index.json"))
        for entry in index["files"] as! [[String: Any]] where entry["kind"] as? String == "binary" {
            let file = entry["file"] as! String
            let (header, payload) = split(try golden(file))
            XCTAssertEqual(try json(header), entry["header"] as? NSDictionary, file)
            XCTAssertEqual(payload.count, entry["payload_bytes"] as? Int, file)
        }
    }

    func testControlMessagesMatchByteForByte() throws {
        let start = try String(decoding: golden("control_start.json"), as: UTF8.self)
        let stop = try String(decoding: golden("control_stop.json"), as: UTF8.self)
        XCTAssertEqual(Control.start([.color, .depth, .depthConfidence, .imu, .pose, .status]).text, start)
        XCTAssertEqual(Control.stop([.color, .status]).text, stop)
        XCTAssertEqual(try Control.parse(start), .start([.color, .depth, .depthConfidence, .imu, .pose, .status]))
        XCTAssertEqual(try Control.parse(stop), .stop([.color, .status]))
    }

    func testErrorReplyMatchesByteForByte() throws {
        let want = try String(decoding: golden("error.json"), as: UTF8.self)
        XCTAssertThrowsError(try Control.parse(#"{"start": ["gps"]}"#)) { error in
            XCTAssertEqual(ErrorReply.text("\(error)"), want)
        }
    }
}

final class WireRefusalTests: XCTestCase {
    func testControlRefusals() {
        for bad in ["nope", "[]", #"{"go": []}"#, #"{"start": "color"}"#, #"{"start": [1]}"#, #"{"start": ["hello"]}"#, #"{"start": [], "stop": []}"#] {
            XCTAssertThrowsError(try Control.parse(bad), bad)
        }
    }

    func testEncoderRefusesWhatTheCodecRefuses() {
        let k = CameraIntrinsics(fx: 1, fy: 1, cx: 0, cy: 0)
        XCTAssertThrowsError(try WireEncoder.encode(.depth(DepthFrame(seq: 0, tNs: 0, width: 2, height: 2, intrinsics: k, millimetres: Data(count: 7)))))
        XCTAssertThrowsError(try WireEncoder.encode(.depthConfidence(DepthConfidenceFrame(seq: 0, tNs: 0, width: 1, height: 1, values: Data([3])))))
        XCTAssertThrowsError(try WireEncoder.encode(.color(ColorFrame(seq: 0, tNs: 0, width: 1, height: 1, intrinsics: k, jpeg: Data([1, 2])))))
        XCTAssertThrowsError(try WireEncoder.encode(.imu(ImuSample(seq: 0, tNs: 0, accelMps2: [0, 0], gyroRps: [0, 0, 0], magUt: nil, attitudeQ: nil))))
        XCTAssertThrowsError(try WireEncoder.encode(.imu(ImuSample(seq: 0, tNs: 0, accelMps2: [0, .nan, 0], gyroRps: [0, 0, 0], magUt: nil, attitudeQ: nil))))
        XCTAssertThrowsError(try WireEncoder.encode(.imu(ImuSample(seq: -1, tNs: 0, accelMps2: [0, 0, 0], gyroRps: [0, 0, 0], magUt: nil, attitudeQ: nil))))
        XCTAssertThrowsError(try WireEncoder.encode(.status(StatusSample(seq: 0, tNs: 0, thermal: .nominal, battery: 1.5, charging: nil, cpuPct: 0,
                                                                         streams: [:], tracking: .normal, reason: nil))))
    }

    func testOptionalFieldsAreNull() throws {
        let imu = try WireEncoder.encode(.imu(ImuSample(seq: 0, tNs: 0, accelMps2: [0, 0, 0], gyroRps: [0, 0, 0], magUt: nil, attitudeQ: nil)))
        let text = String(decoding: imu.dropFirst(4), as: UTF8.self)
        XCTAssertTrue(text.hasSuffix(#""mag_ut":null,"attitude_q":null}"#), text)
        XCTAssertEqual(try WireDecoder.decode(imu).seq, 0)
    }

    func testDecoderRefusesBrokenMessages() throws {
        XCTAssertThrowsError(try WireDecoder.decode(Data([0, 0])))
        XCTAssertThrowsError(try WireDecoder.decode(Data([0, 0, 0, 9, 123])))
        let body = Data(#"{"type":"gps","seq":0,"t_ns":0}"#.utf8)
        XCTAssertThrowsError(try WireDecoder.decode(Data([0, 0, 0, UInt8(body.count)]) + body))
    }
}
