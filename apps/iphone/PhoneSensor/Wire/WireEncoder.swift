import Foundation

/// A sample to bytes: a 4-byte big-endian header length, the header as compact UTF-8 JSON, the payload.
/// Pure: no clock, no counters, no I/O. It refuses what `phonewire.validate` refuses.
enum WireEncoder {
    static func encode(_ message: WireMessage) throws -> Data {
        let (header, payload) = try parts(of: message)
        let body = Data(try header.serialized().utf8)
        var out = Data()
        out.append(contentsOf: withUnsafeBytes(of: UInt32(body.count).bigEndian) { Array($0) })
        out.append(body)
        out.append(payload)
        return out
    }

    private static func base(_ type: WireType, _ seq: Int, _ tNs: Int) throws -> [(String, JSONValue)] {
        guard seq >= 0 else { throw WireError.invalid("seq: expected an integer >= 0, got \(seq)") }
        guard tNs >= 0 else { throw WireError.invalid("t_ns: expected an integer >= 0, got \(tNs)") }
        return [("type", .string(type.rawValue)), ("seq", .int(seq)), ("t_ns", .int(tNs))]
    }

    private static func size(_ w: Int, _ h: Int) throws -> [(String, JSONValue)] {
        guard w >= 1 else { throw WireError.invalid("width: expected an integer >= 1, got \(w)") }
        guard h >= 1 else { throw WireError.invalid("height: expected an integer >= 1, got \(h)") }
        return [("width", .int(w)), ("height", .int(h))]
    }

    private static func intrinsics(_ k: CameraIntrinsics) -> [(String, JSONValue)] {
        [("fx", .double(k.fx)), ("fy", .double(k.fy)), ("cx", .double(k.cx)), ("cy", .double(k.cy))]
    }

    private static func numbers(_ key: String, _ v: [Double], _ n: Int) throws -> JSONValue {
        guard v.count == n else { throw WireError.invalid("\(key): expected \(n) numbers, got \(v.count)") }
        return .array(v.map { .double($0) })
    }

    private static func optionalNumbers(_ key: String, _ v: [Double]?, _ n: Int) throws -> JSONValue {
        guard let v else { return .null }
        return try numbers(key, v, n)
    }

    private static func parts(of message: WireMessage) throws -> (JSONValue, Data) {
        switch message {
        case .hello(let m):
            var streams: [(String, JSONValue)] = []
            for type in WireType.startable {
                guard let info = m.streams[type] else { continue }
                var entry: [(String, JSONValue)] = []
                if [.color, .depth, .depthConfidence].contains(type) {
                    guard let w = info.width, let h = info.height else {
                        throw WireError.invalid("streams.\(type.rawValue): an image type needs width and height")
                    }
                    entry += try size(w, h)
                }
                entry.append(("hz", info.hz.rounded() == info.hz && abs(info.hz) < 1e9 ? .int(Int(info.hz)) : .double(info.hz)))
                streams.append((type.rawValue, .object(entry)))
            }
            guard ["ios", "android"].contains(m.platform) else {
                throw WireError.invalid("platform: expected one of [ios, android], got \(m.platform)")
            }
            let head = try base(.hello, m.seq, m.tNs) + [
                ("wire", .int(Wire.version)), ("platform", .string(m.platform)), ("model", .string(m.model)),
                ("os", .string(m.os)), ("app", .string(m.app)), ("streams", .object(streams)),
            ]
            return (.object(head), Data())
        case .color(let m):
            guard m.jpeg.starts(with: [0xFF, 0xD8]) else { throw WireError.invalid("payload: expected a JPEG (no SOI marker)") }
            let head = try base(.color, m.seq, m.tNs) + size(m.width, m.height) + intrinsics(m.intrinsics)
            return (.object(head), m.jpeg)
        case .depth(let m):
            let need = m.width * m.height * 2
            guard m.millimetres.count == need else {
                throw WireError.invalid("payload: depth \(m.width)x\(m.height) needs \(need) bytes, got \(m.millimetres.count)")
            }
            let head = try base(.depth, m.seq, m.tNs) + size(m.width, m.height) + intrinsics(m.intrinsics)
            return (.object(head), m.millimetres)
        case .depthConfidence(let m):
            let need = m.width * m.height
            guard m.values.count == need else {
                throw WireError.invalid("payload: depth_confidence \(m.width)x\(m.height) needs \(need) bytes, got \(m.values.count)")
            }
            if let top = m.values.max(), top > 2 { throw WireError.invalid("payload: depth_confidence values are 0 to 2, got \(top)") }
            let head = try base(.depthConfidence, m.seq, m.tNs) + size(m.width, m.height)
            return (.object(head), m.values)
        case .imu(let m):
            let head = try base(.imu, m.seq, m.tNs) + [
                ("accel_mps2", numbers("accel_mps2", m.accelMps2, 3)),
                ("gyro_rps", numbers("gyro_rps", m.gyroRps, 3)),
                ("mag_ut", optionalNumbers("mag_ut", m.magUt, 3)),
                ("attitude_q", optionalNumbers("attitude_q", m.attitudeQ, 4)),
            ]
            return (.object(head), Data())
        case .pose(let m):
            let head = try base(.pose, m.seq, m.tNs) + [
                ("transform", numbers("transform", m.transform, 16)),
                ("tracking", .string(m.tracking.rawValue)),
                ("reason", m.reason.map { .string($0) } ?? .null),
            ]
            return (.object(head), Data())
        case .status(let m):
            if let b = m.battery, !(0...1).contains(b) {
                throw WireError.invalid("battery: expected a number from 0 to 1 or null, got \(b)")
            }
            guard m.cpuPct >= 0 else { throw WireError.invalid("cpu_pct: expected a number >= 0, got \(m.cpuPct)") }
            var streams: [(String, JSONValue)] = []
            for type in WireType.allCases {
                guard let s = m.streams[type] else { continue }
                guard [.color, .depth, .depthConfidence, .imu, .pose].contains(type) else {
                    throw WireError.invalid("streams: unknown stream '\(type.rawValue)'")
                }
                guard s.rateHz >= 0 else { throw WireError.invalid("streams.\(type.rawValue).rate_hz: expected a number >= 0, got \(s.rateHz)") }
                guard s.drops >= 0 else { throw WireError.invalid("drops: expected an integer >= 0, got \(s.drops)") }
                streams.append((type.rawValue, .object([("rate_hz", .double(s.rateHz)), ("drops", .int(s.drops))])))
            }
            let head = try base(.status, m.seq, m.tNs) + [
                ("thermal", .string(m.thermal.rawValue)),
                ("battery", m.battery.map { .double($0) } ?? .null),
                ("charging", m.charging.map { .bool($0) } ?? .null),
                ("cpu_pct", .double(m.cpuPct)),
                ("streams", .object(streams)),
                ("tracking", .string(m.tracking.rawValue)),
                ("reason", m.reason.map { .string($0) } ?? .null),
            ]
            return (.object(head), Data())
        }
    }
}
