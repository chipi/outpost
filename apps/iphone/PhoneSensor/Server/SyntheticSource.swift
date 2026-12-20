#if targetEnvironment(simulator)
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// Synthetic frames for the simulator build only (RFC-0047 P-3): the simulator has no camera, LiDAR
/// or motion hardware, so without this the wire could not be exercised there. It is not compiled for
/// a device, and `Sources.forThisBuild()` is the only place that names it. Not the phone's rates or sizes.
final class SyntheticSource: SampleSource, @unchecked Sendable {
    static let color = (width: 64, height: 48)
    static let depth = (width: 32, height: 24)
    private static let tickHz = 50.0

    let streams: [WireType: StreamInfo] = [
        .color: StreamInfo(hz: 10, width: color.width, height: color.height),
        .depth: StreamInfo(hz: 10, width: depth.width, height: depth.height),
        .depthConfidence: StreamInfo(hz: 10, width: depth.width, height: depth.height),
        .imu: StreamInfo(hz: tickHz),
        .pose: StreamInfo(hz: 25),
        .status: StreamInfo(hz: 1),
    ]

    private let queue = DispatchQueue(label: "phone-sensor.synthetic")
    private var emit: (@Sendable (WireMessage) -> Void)?
    private var active: Set<WireType> = []
    private var timer: DispatchSourceTimer?
    private var tick = 0
    private lazy var jpeg: Data = Self.makeJPEG(width: Self.color.width, height: Self.color.height)

    func attach(_ emit: @escaping @Sendable (WireMessage) -> Void) {
        queue.async { self.emit = emit }
    }

    func start(_ types: Set<WireType>) {
        queue.async { [weak self] in
            guard let self else { return }
            self.active.formUnion(types)
            guard self.timer == nil else { return }
            let t = DispatchSource.makeTimerSource(queue: self.queue)
            t.schedule(deadline: .now(), repeating: 1 / Self.tickHz)
            t.setEventHandler { [weak self] in self?.fire() }
            t.resume()
            self.timer = t
        }
    }

    func stop(_ types: Set<WireType>) {
        queue.async {
            self.active.subtract(types)
            if self.active.isEmpty { self.timer?.cancel(); self.timer = nil }
        }
    }

    private func fire() {
        tick += 1
        guard let emit else { return }
        let t = PhoneClock.nowNs()
        let phase = Double(tick) / Self.tickHz
        if active.contains(.imu) {
            emit(.imu(ImuSample(seq: 0, tNs: t, accelMps2: [0.1 * sin(phase), 0.1 * cos(phase), -9.81], gyroRps: [0, 0, 0.5],
                                magUt: [20, 5, -40], attitudeQ: [0, 0, sin(phase / 2), cos(phase / 2)])))
        }
        if tick % 2 == 0, active.contains(.pose) {
            emit(.pose(PoseSample(seq: 0, tNs: t, transform: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.1 * sin(phase), 0, 0, 1],
                                  tracking: .normal, reason: nil)))
        }
        if tick % 5 == 0 {
            let k = CameraIntrinsics(fx: 50, fy: 50, cx: Double(Self.color.width) / 2, cy: Double(Self.color.height) / 2)
            if active.contains(.color) {
                emit(.color(ColorFrame(seq: 0, tNs: t, width: Self.color.width, height: Self.color.height, intrinsics: k, jpeg: jpeg)))
            }
            let (dw, dh) = Self.depth
            if active.contains(.depth) {
                var mm = Data(capacity: dw * dh * 2)
                for _ in 0..<dh { for x in 0..<dw { let v = UInt16(500 + 20 * x + 5 * (tick % 20)); mm.append(UInt8(v & 255)); mm.append(UInt8(v >> 8)) } }
                emit(.depth(DepthFrame(seq: 0, tNs: t, width: dw, height: dh, intrinsics: CameraIntrinsics(fx: 25, fy: 25, cx: Double(dw) / 2, cy: Double(dh) / 2), millimetres: mm)))
            }
            if active.contains(.depthConfidence) {
                emit(.depthConfidence(DepthConfidenceFrame(seq: 0, tNs: t, width: dw, height: dh, values: Data((0..<dw * dh).map { UInt8($0 % 3) }))))
            }
        }
        if tick % Int(Self.tickHz) == 0, active.contains(.status) {
            // `streams` is filled in by the server, which counts what it sends.
            emit(.status(StatusSample(seq: 0, tNs: t, thermal: .nominal, battery: nil, charging: nil, cpuPct: 0, streams: [:], tracking: .normal, reason: nil)))
        }
    }

    private static func makeJPEG(width: Int, height: Int) -> Data {
        var pixels = [UInt8](repeating: 255, count: width * height * 4)
        for y in 0..<height { for x in 0..<width {
            let i = (y * width + x) * 4
            pixels[i] = UInt8(x * 255 / width); pixels[i + 1] = UInt8(y * 255 / height); pixels[i + 2] = 128
        } }
        let image = pixels.withUnsafeMutableBytes {
            CGContext(data: $0.baseAddress, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                      space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!.makeImage()!
        }
        let out = NSMutableData()
        let dest = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil)!
        CGImageDestinationAddImage(dest, image, nil)
        CGImageDestinationFinalize(dest)
        return out as Data
    }
}
#endif
