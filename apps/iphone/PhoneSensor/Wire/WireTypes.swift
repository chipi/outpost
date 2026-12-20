import Foundation

/// The phone wire, version 1 (apps/phone/WIRE.md). The Python codec, `outpost_sensor/phonewire.py`, is
/// the reference; `apps/phone/golden/` holds its bytes, which the tests here reproduce.
enum Wire {
    static let version = 1
}

enum WireType: String, CaseIterable, Sendable {
    case hello, color, depth
    case depthConfidence = "depth_confidence"
    case imu, pose, status

    /// What a reader may start: everything but `hello`.
    static var startable: [WireType] { allCases.filter { $0 != .hello } }
}

enum Tracking: String, Sendable { case normal, limited, notAvailable = "not_available" }

enum Thermal: String, Sendable { case nominal, fair, serious, critical }

/// Every refusal names the field, as the codec's ValueError does.
enum WireError: Error, Equatable, CustomStringConvertible {
    case nonFinite
    case invalid(String)

    var description: String {
        switch self {
        case .nonFinite: return "header: non-finite numbers are not allowed"
        case .invalid(let why): return why
        }
    }
}

struct CameraIntrinsics: Equatable, Sendable {
    var fx, fy, cx, cy: Double
}

/// One entry of `hello`'s `streams`: `hz`, and `width` and `height` for the image types.
struct StreamInfo: Equatable, Sendable {
    var hz: Double
    var width: Int? = nil
    var height: Int? = nil
}

struct StreamStats: Equatable, Sendable {
    var rateHz: Double
    var drops: Int
}

struct Hello: Equatable, Sendable {
    var seq = 0
    var tNs: Int
    var platform = "ios"
    var model: String
    var os: String
    var app: String
    var streams: [WireType: StreamInfo]
}

struct ColorFrame: Equatable, Sendable {
    var seq: Int
    var tNs: Int
    var width: Int
    var height: Int
    var intrinsics: CameraIntrinsics
    var jpeg: Data
}

struct DepthFrame: Equatable, Sendable {
    var seq: Int
    var tNs: Int
    var width: Int
    var height: Int
    var intrinsics: CameraIntrinsics
    /// uint16 little-endian millimetres, row-major; 0 is no measurement.
    var millimetres: Data
}

struct DepthConfidenceFrame: Equatable, Sendable {
    var seq: Int
    var tNs: Int
    var width: Int
    var height: Int
    /// uint8 per pixel, 0 (low), 1 (medium), 2 (high).
    var values: Data
}

struct ImuSample: Equatable, Sendable {
    var seq: Int
    var tNs: Int
    var accelMps2: [Double]
    var gyroRps: [Double]
    var magUt: [Double]?
    var attitudeQ: [Double]?
}

struct PoseSample: Equatable, Sendable {
    var seq: Int
    var tNs: Int
    /// 4 x 4, column-major: the camera's pose in the world.
    var transform: [Double]
    var tracking: Tracking
    var reason: String?
}

struct StatusSample: Equatable, Sendable {
    var seq: Int
    var tNs: Int
    var thermal: Thermal
    var battery: Double?
    var charging: Bool?
    var cpuPct: Double
    var streams: [WireType: StreamStats]
    var tracking: Tracking
    var reason: String?
}

enum WireMessage: Equatable, Sendable {
    case hello(Hello)
    case color(ColorFrame)
    case depth(DepthFrame)
    case depthConfidence(DepthConfidenceFrame)
    case imu(ImuSample)
    case pose(PoseSample)
    case status(StatusSample)

    var type: WireType {
        switch self {
        case .hello: return .hello
        case .color: return .color
        case .depth: return .depth
        case .depthConfidence: return .depthConfidence
        case .imu: return .imu
        case .pose: return .pose
        case .status: return .status
        }
    }

    var seq: Int {
        switch self {
        case .hello(let m): return m.seq
        case .color(let m): return m.seq
        case .depth(let m): return m.seq
        case .depthConfidence(let m): return m.seq
        case .imu(let m): return m.seq
        case .pose(let m): return m.seq
        case .status(let m): return m.seq
        }
    }

    func with(seq: Int) -> WireMessage {
        switch self {
        case .hello(var m): m.seq = seq; return .hello(m)
        case .color(var m): m.seq = seq; return .color(m)
        case .depth(var m): m.seq = seq; return .depth(m)
        case .depthConfidence(var m): m.seq = seq; return .depthConfidence(m)
        case .imu(var m): m.seq = seq; return .imu(m)
        case .pose(var m): m.seq = seq; return .pose(m)
        case .status(var m): m.seq = seq; return .status(m)
        }
    }
}
