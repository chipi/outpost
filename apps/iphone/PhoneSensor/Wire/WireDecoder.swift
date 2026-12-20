import Foundation

/// Bytes to a sample, with the checks of `phonewire.unpack`: the length prefix, UTF-8 JSON, the
/// header's fields and the payload's size. The app only receives text, so this serves the tests and
/// whatever later reads a recording; it is the encoder's inverse.
enum WireDecoder {
    static func decode(_ message: Data) throws -> WireMessage {
        let bytes = [UInt8](message)
        guard bytes.count >= 4 else {
            throw WireError.invalid("message: \(bytes.count) bytes, shorter than the 4-byte header length")
        }
        let n = bytes[0..<4].reduce(0) { $0 << 8 | Int($1) }
        guard 4 + n <= bytes.count else {
            throw WireError.invalid("header length: \(n) bytes announced, \(bytes.count - 4) present")
        }
        let object: Any
        do {
            object = try JSONSerialization.jsonObject(with: Data(bytes[4..<4 + n]))
        } catch {
            throw WireError.invalid("header: not UTF-8 JSON (\(error.localizedDescription))")
        }
        guard let h = object as? [String: Any] else { throw WireError.invalid("header: expected an object") }
        return try decode(header: Header(h), payload: Data(bytes[(4 + n)...]))
    }

    private static func decode(header h: Header, payload: Data) throws -> WireMessage {
        let rawType = try h.string("type")
        guard let type = WireType(rawValue: rawType) else {
            throw WireError.invalid("type: expected one of \(WireType.allCases.map(\.rawValue)), got '\(rawType)'")
        }
        let seq = try h.int("seq"), tNs = try h.int("t_ns")
        if [.hello, .imu, .pose, .status].contains(type), !payload.isEmpty {
            throw WireError.invalid("payload: \(type.rawValue) has none, got \(payload.count) bytes")
        }
        switch type {
        case .hello:
            guard try h.int("wire") == Wire.version else { throw WireError.invalid("wire: expected \(Wire.version)") }
            let platform = try h.string("platform")
            guard ["ios", "android"].contains(platform) else { throw WireError.invalid("platform: expected one of [ios, android], got '\(platform)'") }
            var streams: [WireType: StreamInfo] = [:]
            for (name, value) in try h.object("streams").raw {
                guard let t = WireType(rawValue: name), t != .hello else { throw WireError.invalid("streams: unknown type '\(name)'") }
                guard let dict = value as? [String: Any] else { throw WireError.invalid("streams.\(name): expected an object") }
                let e = Header(dict)
                var info = StreamInfo(hz: try e.number("hz"))
                if [.color, .depth, .depthConfidence].contains(t) {
                    info.width = try e.int("width", minimum: 1)
                    info.height = try e.int("height", minimum: 1)
                }
                streams[t] = info
            }
            return .hello(Hello(seq: seq, tNs: tNs, platform: platform, model: try h.string("model"), os: try h.string("os"),
                                app: try h.string("app"), streams: streams))
        case .color:
            guard payload.starts(with: [0xFF, 0xD8]) else { throw WireError.invalid("payload: expected a JPEG (no SOI marker)") }
            return .color(ColorFrame(seq: seq, tNs: tNs, width: try h.int("width", minimum: 1), height: try h.int("height", minimum: 1),
                                     intrinsics: try h.intrinsics(), jpeg: payload))
        case .depth:
            let w = try h.int("width", minimum: 1), ht = try h.int("height", minimum: 1)
            guard payload.count == w * ht * 2 else {
                throw WireError.invalid("payload: depth \(w)x\(ht) needs \(w * ht * 2) bytes, got \(payload.count)")
            }
            return .depth(DepthFrame(seq: seq, tNs: tNs, width: w, height: ht, intrinsics: try h.intrinsics(), millimetres: payload))
        case .depthConfidence:
            let w = try h.int("width", minimum: 1), ht = try h.int("height", minimum: 1)
            guard payload.count == w * ht else {
                throw WireError.invalid("payload: depth_confidence \(w)x\(ht) needs \(w * ht) bytes, got \(payload.count)")
            }
            if let top = payload.max(), top > 2 { throw WireError.invalid("payload: depth_confidence values are 0 to 2, got \(top)") }
            return .depthConfidence(DepthConfidenceFrame(seq: seq, tNs: tNs, width: w, height: ht, values: payload))
        case .imu:
            return .imu(ImuSample(seq: seq, tNs: tNs, accelMps2: try h.numbers("accel_mps2", 3)!, gyroRps: try h.numbers("gyro_rps", 3)!,
                                  magUt: try h.numbers("mag_ut", 3, nullable: true), attitudeQ: try h.numbers("attitude_q", 4, nullable: true)))
        case .pose:
            return .pose(PoseSample(seq: seq, tNs: tNs, transform: try h.numbers("transform", 16)!, tracking: try h.tracking(), reason: try h.optionalString("reason")))
        case .status:
            let raw = try h.string("thermal")
            guard let thermal = Thermal(rawValue: raw) else { throw WireError.invalid("thermal: expected one of [nominal, fair, serious, critical], got '\(raw)'") }
            var battery: Double?
            if !h.isNull("battery") {
                battery = try h.number("battery")
                if !(0...1).contains(battery!) { throw WireError.invalid("battery: expected a number from 0 to 1 or null, got \(battery!)") }
            }
            let cpu = try h.number("cpu_pct")
            guard cpu >= 0 else { throw WireError.invalid("cpu_pct: expected a number >= 0, got \(cpu)") }
            var streams: [WireType: StreamStats] = [:]
            for (name, value) in try h.object("streams").raw {
                guard let t = WireType(rawValue: name), [.color, .depth, .depthConfidence, .imu, .pose].contains(t) else {
                    throw WireError.invalid("streams: unknown stream '\(name)'")
                }
                guard let dict = value as? [String: Any] else { throw WireError.invalid("streams.\(name): expected an object") }
                let e = Header(dict)
                let rate = try e.number("rate_hz")
                guard rate >= 0 else { throw WireError.invalid("streams.\(name).rate_hz: expected a number >= 0, got \(rate)") }
                streams[t] = StreamStats(rateHz: rate, drops: try e.int("drops"))
            }
            return .status(StatusSample(seq: seq, tNs: tNs, thermal: thermal, battery: battery, charging: try h.optionalBool("charging"),
                                        cpuPct: cpu, streams: streams, tracking: try h.tracking(), reason: try h.optionalString("reason")))
        }
    }
}

/// A decoded JSON object read the strict way the codec does: a boolean is not a number, a float is not an integer.
private struct Header {
    let raw: [String: Any]
    init(_ raw: [String: Any]) { self.raw = raw }

    private func isBool(_ v: Any) -> Bool { (v as? NSNumber).map { CFGetTypeID($0) == CFBooleanGetTypeID() } ?? false }

    func isNull(_ key: String) -> Bool { raw[key] == nil || raw[key] is NSNull }

    func int(_ key: String, minimum: Int = 0) throws -> Int {
        guard let v = raw[key], !isBool(v), let n = v as? NSNumber, CFNumberIsFloatType(n) == false, n.intValue >= minimum else {
            throw WireError.invalid("\(key): expected an integer >= \(minimum), got \(raw[key].map { "\($0)" } ?? "nothing")")
        }
        return n.intValue
    }

    func number(_ key: String) throws -> Double {
        guard let v = raw[key], !isBool(v), let n = v as? NSNumber, n.doubleValue.isFinite else {
            throw WireError.invalid("\(key): expected a finite number, got \(raw[key].map { "\($0)" } ?? "nothing")")
        }
        return n.doubleValue
    }

    func string(_ key: String) throws -> String {
        guard let s = raw[key] as? String else { throw WireError.invalid("\(key): expected a string, got \(raw[key].map { "\($0)" } ?? "nothing")") }
        return s
    }

    func optionalString(_ key: String) throws -> String? {
        isNull(key) ? nil : try string(key)
    }

    func optionalBool(_ key: String) throws -> Bool? {
        if isNull(key) { return nil }
        guard let v = raw[key], isBool(v), let b = v as? Bool else { throw WireError.invalid("\(key): expected true, false or null, got \(raw[key]!)") }
        return b
    }

    func object(_ key: String) throws -> Header {
        guard let d = raw[key] as? [String: Any] else { throw WireError.invalid("\(key): expected an object, got \(raw[key].map { "\($0)" } ?? "nothing")") }
        return Header(d)
    }

    func numbers(_ key: String, _ n: Int, nullable: Bool = false) throws -> [Double]? {
        if nullable && isNull(key) { return nil }
        guard let list = raw[key] as? [Any], list.count == n else {
            throw WireError.invalid("\(key): expected \(n) numbers\(nullable ? " or null" : ""), got \(raw[key].map { "\($0)" } ?? "nothing")")
        }
        return try list.map {
            guard !isBool($0), let x = $0 as? NSNumber, x.doubleValue.isFinite else { throw WireError.invalid("\(key): expected a finite number, got \($0)") }
            return x.doubleValue
        }
    }

    func intrinsics() throws -> CameraIntrinsics {
        CameraIntrinsics(fx: try number("fx"), fy: try number("fy"), cx: try number("cx"), cy: try number("cy"))
    }

    func tracking() throws -> Tracking {
        let s = try string("tracking")
        guard let t = Tracking(rawValue: s) else { throw WireError.invalid("tracking: expected one of [normal, limited, not_available], got '\(s)'") }
        return t
    }
}
