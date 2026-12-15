// Loaded into the Mac Sender process. No files, network, microphone or display capture.
import Foundation
import CoreGraphics
import CoreText
import ScreenCaptureKit
import Vision
import CoreML

@_cdecl("vj_access")
public func accessScreen(_ prompt: Int32) -> Int32 {
    if CGPreflightScreenCaptureAccess() { return 1 }
    return prompt != 0 && CGRequestScreenCaptureAccess() ? 1 : 0
}

private final class ResultBox: @unchecked Sendable {
    let done = DispatchSemaphore(value: 0)
    var image: CGImage?
}

// Called off the UI thread. The callback retains no pointers into the caller.
@_cdecl("vj_capture")
public func capture(_ pid: Int32, _ dest: UnsafeMutableRawPointer, _ capacity: Int32) -> Int32 {
    guard pid > 0, CGPreflightScreenCaptureAccess() else { return -1 }
    let result = ResultBox()
    Task.detached {
        defer { result.done.signal() }
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
            let windows = content.windows.filter {
                $0.owningApplication?.processID == pid &&
                $0.owningApplication?.applicationName.lowercased().hasPrefix("rekordbox") == true &&
                $0.windowLayer == 0 && $0.frame.width >= 980 && $0.frame.height >= 440
            }
            guard let window = windows.max(by: { $0.frame.width < $1.frame.width }) else { return }
            let filter = SCContentFilter(desktopIndependentWindow: window)
            let config = SCStreamConfiguration()
            // Single-window capture ignores sourceRect. Match the window aspect
            // ratio first, then keep only the top 420 points for layout detection.
            let width = Int(window.frame.width), height = Int(window.frame.height)
            guard width <= 5120, height <= 3200 else { return }
            config.width = width * 2
            config.height = height * 2
            config.scalesToFit = true
            config.showsCursor = false
            config.ignoreShadowsSingleWindow = true
            let windowImage = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
            guard windowImage.width == config.width, windowImage.height == config.height else { return }
            result.image = windowImage.cropping(to: CGRect(x: 0, y: 0, width: config.width, height: 840))
        } catch { return }
    }
    guard result.done.wait(timeout: .now() + 4) == .success, let image = result.image,
          image.height == 840, image.width * 840 * 4 <= Int(capacity) else { return 0 }
    guard let context = CGContext(data: dest, width: image.width, height: image.height, bitsPerComponent: 8,
        bytesPerRow: image.width * 4, space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue)
        else { return 0 }
    context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
    return Int32(image.width)
}

// Input is a single grayscale row of text, never the whole window.
@_cdecl("vj_recognize")
public func recognize(_ pixels: UnsafeRawPointer, _ width: Int32, _ height: Int32,
                      _ output: UnsafeMutableRawPointer, _ capacity: Int32) -> Int32 {
    return autoreleasepool {
        let w = Int(width), h = Int(height)
        guard w > 0, w <= 5000, h > 0, h <= 320 else { return 0 }
        let data = Data(bytes: pixels, count: w*h)
        guard let provider = CGDataProvider(data: data as CFData),
              let image = CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 8,
                  bytesPerRow: w, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: [],
                  provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
              else { return 0 }
        // Vision needs enough space around a single line to detect its baseline.
        // Resample small text once with edge smoothing. Pixel repetition
        // creates jagged ascenders that Vision can mistake for round letters.
        let scale = max(1, min(3, 155 / h, 4900 / w))
        let lineW = w * scale, lineH = h * scale
        let pageH = max(256, lineH+80), pageW = max(640,lineW+64)
        guard let page = CGContext(data: nil, width: pageW, height: pageH, bitsPerComponent: 8,
            bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return 0 }
        page.setFillColor(gray: 1, alpha: 1)
        page.fill(CGRect(x: 0,y: 0,width: pageW,height: pageH))
        page.interpolationQuality = .high
        page.draw(image, in: CGRect(x: 24, y: (pageH-lineH)/2, width: lineW, height: lineH))
        guard let rgb = page.makeImage() else { return 0 }
        for languages in [["ja-JP", "en-US"], ["en-US"]] {
            let req = VNRecognizeTextRequest()
            req.recognitionLevel = .accurate
            req.recognitionLanguages = languages
            req.usesLanguageCorrection = false
            req.minimumTextHeight = 0.025
            if let devices = try? req.supportedComputeStageDevices,
               let cpu = devices[.main]?.first(where: { if case .cpu = $0 { return true }; return false }) {
                req.setComputeDevice(cpu, for: .main)
            }
            do {
                try VNImageRequestHandler(cgImage: rgb, options: [:]).perform([req])
                if req.results?.isEmpty != false { continue }
                let rows = (req.results ?? []).sorted { $0.boundingBox.minX < $1.boundingBox.minX }
                let choices = rows.compactMap { $0.topCandidates(1).first }
                guard choices.count == rows.count else { continue }
                let words = choices.map { $0.string }
                let hasCJK = words.contains { $0.range(of: "[ぁ-ヿ一-龯]", options: .regularExpression) != nil }
                if !hasCJK && languages.count > 1 { continue }
                if choices.contains(where: { $0.confidence < 0.08 }) { return -3 }
                let chars = Array(words.joined(separator: " ").utf8)
                guard chars.count > 0, chars.count < Int(capacity) else { return 0 }
                chars.withUnsafeBytes { output.copyMemory(from: $0.baseAddress!, byteCount: chars.count) }
                return Int32(chars.count)
            } catch { return -1000 - Int32(clamping: (error as NSError).code) }
        }
        return -2
    }
}

// Synthetic text for CI, no permission request and no screen access.
@_cdecl("vj_fixture")
public func fixture(_ pixels: UnsafeMutableRawPointer, _ kind: Int32) {
    guard let context = CGContext(data: pixels, width: 900, height: 96, bitsPerComponent: 8,
        bytesPerRow: 900, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: 0) else { return }
    context.setFillColor(gray: 1, alpha: 1)
    context.fill(CGRect(x: 0, y: 0, width: 900, height: 96))
    let text = kind == 1 ? "Ghost Sequence" : (kind == 2 ? "Blue Bird" : "ピースサイン")
    let attrs: [NSAttributedString.Key: Any] = [
        NSAttributedString.Key(kCTFontAttributeName as String): CTFontCreateWithName((kind == 3 ? "HiraginoSans-W6" : "Helvetica-Bold") as CFString, 54, nil),
        NSAttributedString.Key(kCTForegroundColorAttributeName as String): CGColor(gray: 0, alpha: 1)
    ]
    context.textPosition = CGPoint(x: 14, y: 26)
    CTLineDraw(CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attrs)), context)
}
