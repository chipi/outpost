import Foundation
import simd

/// The numeric conversions between ARKit's and Core Motion's values and WIRE.md's, pure so they are
/// tested without a camera. Nothing here touches a framework.
enum Conversions {
    /// ARKit's `sceneDepth.depthMap` is float32 metres; the wire is uint16 little-endian millimetres,
    /// 0 for no measurement. NaN, infinity, zero, negative and anything past 65.535 m become 0.
    /// `bytesPerRow` may exceed `width * 4`: pixel buffers pad their rows.
    static func millimetres(metres base: UnsafeRawPointer, width: Int, height: Int, bytesPerRow: Int) -> Data {
        var out = Data(count: width * height * 2)
        out.withUnsafeMutableBytes { dst in
            for y in 0..<height {
                let row = base.advanced(by: y * bytesPerRow).assumingMemoryBound(to: Float32.self)
                for x in 0..<width {
                    let mm = (Double(row[x]) * 1000).rounded()
                    let v: UInt16 = mm.isFinite && mm >= 1 && mm <= 65535 ? UInt16(mm) : 0
                    let i = (y * width + x) * 2
                    dst[i] = UInt8(v & 0xFF)
                    dst[i + 1] = UInt8(v >> 8)
                }
            }
        }
        return out
    }

    /// ARKit's `confidenceMap` is one byte per pixel, `ARConfidenceLevel` 0 (low), 1 (medium), 2 (high);
    /// the wire wants the same, tightly packed. A value past 2 is clamped to 2 rather than sent invalid.
    static func confidence(_ base: UnsafeRawPointer, width: Int, height: Int, bytesPerRow: Int) -> Data {
        var out = Data(count: width * height)
        out.withUnsafeMutableBytes { dst in
            for y in 0..<height {
                let row = base.advanced(by: y * bytesPerRow).assumingMemoryBound(to: UInt8.self)
                for x in 0..<width { dst[y * width + x] = min(row[x], 2) }
            }
        }
        return out
    }

    /// The intrinsics of an image `from` pixels across, for the same view resampled to `to`. Pixel
    /// origin top-left, as ARKit gives them (not verified on a device); the principal point scales
    /// with the image like the focal lengths do.
    static func scaled(_ k: CameraIntrinsics, from: (width: Int, height: Int), to: (width: Int, height: Int)) -> CameraIntrinsics {
        let sx = Double(to.width) / Double(from.width)
        let sy = Double(to.height) / Double(from.height)
        return CameraIntrinsics(fx: k.fx * sx, fy: k.fy * sy, cx: k.cx * sx, cy: k.cy * sy)
    }

    /// The colour size for an image of `source`: the default 640 wide (PRD-008 decision 4), the height
    /// from the same aspect, rounded to even. An image already narrower is not enlarged.
    static func colorSize(for source: (width: Int, height: Int), defaultWidth: Int = ColorDefaults.width) -> (width: Int, height: Int) {
        guard source.width > 0, source.height > 0 else { return (defaultWidth, ColorDefaults.height) }
        guard source.width > defaultWidth else { return source }
        let h = (Double(defaultWidth) * Double(source.height) / Double(source.width) / 2).rounded() * 2
        return (defaultWidth, max(2, Int(h)))
    }

    /// A 4 x 4 transform as WIRE.md's 16 numbers: column-major, the camera's pose in the world.
    static func columnMajor(_ m: simd_float4x4) -> [Double] {
        [m.columns.0, m.columns.1, m.columns.2, m.columns.3].flatMap { c in [Double(c.x), Double(c.y), Double(c.z), Double(c.w)] }
    }

    static let standardGravity = 9.80665

    /// Core Motion's `userAcceleration` and `gravity` are in units of g, in the device frame, and point
    /// the opposite way from what an accelerometer measures (face up, gravity is z = -1). WIRE.md's
    /// `accel_mps2` is the specific force, +9.81 along the axis pointing up at rest, so the sum is negated
    /// and scaled to m/s^2.
    static func accelMps2(user: [Double], gravity: [Double]) -> [Double] {
        zip(user, gravity).map { -($0 + $1) * standardGravity }
    }
}

enum ColorDefaults {
    static let width = 640
    static let height = 480
    static let hz = 15.0
}

/// Takes at most `hz` samples a second out of a faster stream, by the stream's own timestamps (not
/// the arrival time, which jitters with the queue). A sample within an eighth of an interval of the
/// next due time still counts, so timestamp jitter does not skip a due sample.
struct Decimator {
    let interval: Int
    private var nextDue: Int?

    init(hz: Double) {
        interval = Int((1e9 / hz).rounded())
    }

    mutating func take(_ tNs: Int) -> Bool {
        guard let due = nextDue else { nextDue = tNs + interval; return true }
        guard tNs >= due - interval / 8 else { return false }
        // stay on the grid unless the stream stalled for longer than an interval
        nextDue = tNs - due > interval ? tNs + interval : due + interval
        return true
    }

    mutating func reset() { nextDue = nil }
}

/// A bounded, keep-newest mailbox for one value: a put over an unread value displaces it, and the
/// displacement is reported so it can be counted as a drop.
struct Mailbox<T> {
    private var value: T?

    /// True if an unread value was displaced.
    mutating func put(_ new: T) -> Bool {
        let displaced = value != nil
        value = new
        return displaced
    }

    mutating func take() -> T? {
        defer { value = nil }
        return value
    }

    mutating func clear() { value = nil }
}
