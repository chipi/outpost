import CoreImage
import ImageIO
import CoreImage.CIFilterBuiltins
import CoreVideo

/// A camera frame to a JPEG of a given size, scaled and compressed in Core Image (on the GPU where
/// there is one). RFC-0047 5.1 names this and Image I/O's `CGImageDestination` as the candidates and
/// leaves the choice to a measurement on the phone, which was not made: this is the first, unmeasured.
final class JPEGEncoder: @unchecked Sendable {
    static let quality = 0.7

    private let context = CIContext()

    /// The image is not rotated: the wire's colour is the sensor's landscape-right image (WIRE.md).
    func encode(_ buffer: CVPixelBuffer, width: Int, height: Int) -> Data? {
        let image = CIImage(cvPixelBuffer: buffer)
        let extent = image.extent
        guard extent.width > 0, extent.height > 0 else { return nil }
        let scale = Double(width) / extent.width
        let filter = CIFilter.lanczosScaleTransform()
        filter.inputImage = image
        filter.scale = Float(scale)
        filter.aspectRatio = Float((Double(height) / extent.height) / scale)
        guard let scaled = filter.outputImage?.cropped(to: CGRect(x: 0, y: 0, width: width, height: height)),
              let space = CGColorSpace(name: CGColorSpace.sRGB) else { return nil }
        let key = CIImageRepresentationOption(rawValue: kCGImageDestinationLossyCompressionQuality as String)
        return context.jpegRepresentation(of: scaled, colorSpace: space, options: [key: Self.quality])
    }
}
