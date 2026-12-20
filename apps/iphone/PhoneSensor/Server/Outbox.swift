import Foundation

extension WireMessage {
    var tNs: Int {
        switch self {
        case .hello(let m): return m.tNs
        case .color(let m): return m.tNs
        case .depth(let m): return m.tNs
        case .depthConfidence(let m): return m.tNs
        case .imu(let m): return m.tNs
        case .pose(let m): return m.tNs
        case .status(let m): return m.tNs
        }
    }
}

/// What waits to be sent, per type, under RFC-0047 section 5's drop policies. A value, not a
/// connection: the server feeds it samples and completions, the tests feed it a stalled one.
///
/// - `color`, `pose`, `status`: one slot, the newest wins; the displaced sample is a counted drop.
/// - `depth` and `depth_confidence`: one slot each, and the pair goes or is dropped together: a
///   confidence is held until its depth has been handed out, and is dropped with it.
/// - `imu`: a ring of `imuRing` samples, the oldest dropped when full, since an integrator wants
///   every sample it can have.
///
/// One send per type is in flight at a time, so the queue is bounded: at most `imuRing` + 5 samples.
/// A dropped sample's `seq` was already spent by the server, so the reader sees the gap.
struct Outbox {
    static let imuRing = 256

    private var queued: [WireType: [WireMessage]] = [:]
    private var busy: Set<WireType> = []
    private var droppedDepth: [Int] = []
    private(set) var drops: [WireType: Int] = [:]

    var started: Set<WireType> { Set(queued.keys) }

    mutating func start(_ type: WireType) {
        queued[type] = []
        busy.remove(type)
        drops[type] = 0
    }

    mutating func stop(_ type: WireType) {
        queued[type] = nil
        busy.remove(type)
        drops[type] = nil
    }

    /// A sample the source gave up on before it reached here (a colour frame found the encoder busy).
    mutating func noteDropped(_ type: WireType) {
        guard queued[type] != nil else { return }
        drops[type, default: 0] += 1
    }

    mutating func offer(_ message: WireMessage) {
        let type = message.type
        guard var line = queued[type] else { return }
        defer { queued[type] = line }
        switch type {
        case .imu:
            line.append(message)
            if line.count > Self.imuRing {
                line.removeFirst()
                drops[type, default: 0] += 1
            }
        case .depth:
            if let old = line.first {
                drops[type, default: 0] += 1
                droppedDepth.append(old.tNs)
                if droppedDepth.count > 8 { droppedDepth.removeFirst() }
                dropConfidence(of: old.tNs)
            }
            line = [message]
        case .depthConfidence:
            if droppedDepth.contains(message.tNs) {
                drops[type, default: 0] += 1
                return
            }
            if !line.isEmpty { drops[type, default: 0] += 1 }
            line = [message]
        default:
            if !line.isEmpty { drops[type, default: 0] += 1 }
            line = [message]
        }
    }

    /// Everything that may go now, oldest first per type; each type returned is marked in flight until `completed`.
    mutating func ready() -> [WireMessage] {
        var out: [WireMessage] = []
        for type in WireType.startable where !busy.contains(type) {
            guard let next = queued[type]?.first else { continue }
            if type == .depthConfidence, queued[.depth]?.first?.tNs == next.tNs { continue }
            queued[type]?.removeFirst()
            busy.insert(type)
            out.append(next)
            // the confidence waited on this depth: it may go in the same pass
            if type == .depth, !busy.contains(.depthConfidence), let c = queued[.depthConfidence]?.first, c.tNs == next.tNs {
                queued[.depthConfidence]?.removeFirst()
                busy.insert(.depthConfidence)
                out.append(c)
            }
        }
        return out
    }

    mutating func completed(_ type: WireType) {
        busy.remove(type)
    }

    private mutating func dropConfidence(of tNs: Int) {
        guard let c = queued[.depthConfidence], c.contains(where: { $0.tNs == tNs }) else { return }
        queued[.depthConfidence] = c.filter { $0.tNs != tNs }
        drops[.depthConfidence, default: 0] += 1
    }
}
