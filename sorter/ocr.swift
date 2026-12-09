// OCR helper for sort_worksheets.py, built on Apple's Vision framework.
//
//   ocr page <image>
//       OCRs the image in all four 90° rotations (on top of its EXIF orientation),
//       keeps the rotation that reads best, and prints the text it found.
//   ocr crop <image> <rotation> <x> <y> <w> <h> [<x> <y> <w> <h> ...]
//       Rotates the image, cuts out each normalized rect (origin top-left),
//       enlarges it, and OCRs it.
//   ocr save <image> <rotation> <out.png|.jpg> <x> <y> <w> <h> [<maxSide>]
//       Writes one upright crop as PNG or JPEG, optionally shrunk to maxSide pixels.
//
// Output is one JSON object on stdout. Boxes are normalized [x, y, w, h], origin top-left.
import CoreImage
import ImageIO
import Foundation
import Vision

let ctx = CIContext(options: nil)

func load(_ path: String) -> CIImage? {
    CIImage(contentsOf: URL(fileURLWithPath: path), options: [.applyOrientationProperty: true])
}

/// Rotate clockwise by `quarterTurns` * 90°.
func rotated(_ img: CIImage, _ quarterTurns: Int) -> CIImage {
    let o: CGImagePropertyOrientation = [.up, .right, .down, .left][((quarterTurns % 4) + 4) % 4]
    let r = img.oriented(o)
    return r.transformed(by: CGAffineTransform(translationX: -r.extent.minX, y: -r.extent.minY))
}

func recognize(_ img: CIImage, maxSide: CGFloat? = nil,
               level: VNRequestTextRecognitionLevel = .accurate) -> [[String: Any]] {
    var im = img
    if let m = maxSide {
        let s = m / max(im.extent.width, im.extent.height)
        if s < 1 { im = im.transformed(by: CGAffineTransform(scaleX: s, y: s)) }
    }
    guard let cg = ctx.createCGImage(im, from: im.extent) else { return [] }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = level
    req.usesLanguageCorrection = false
    req.recognitionLanguages = ["en-US"]
    req.minimumTextHeight = 0
    try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
    var out: [[String: Any]] = []
    for obs in req.results ?? [] {
        let cands = obs.topCandidates(5)
        guard let best = cands.first else { continue }
        let b = obs.boundingBox
        out.append([
            "text": best.string,
            "conf": best.confidence,
            "alts": cands.dropFirst().map { ["text": $0.string, "conf": $0.confidence] as [String: Any] },
            "box": [b.minX, 1 - b.maxY, b.width, b.height],
            // Reading direction: from the text's top-left to its top-right corner (origin
            // top-left), so upside-down or sideways text shows which way the page is turned.
            "dir": [obs.topRight.x - obs.topLeft.x, obs.topLeft.y - obs.topRight.y],
        ])
    }
    return out
}

func score(_ lines: [[String: Any]]) -> Double {
    lines.reduce(0.0) { acc, l in
        let t = l["text"] as! String
        let c = Double(l["conf"] as! Float)
        return acc + c * Double(t.filter { $0.isLetter }.count)
    }
}

func emit(_ obj: [String: Any]) {
    let d = try! JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys])
    print(String(data: d, encoding: .utf8)!)
}

let args = Array(CommandLine.arguments.dropFirst())
guard args.count >= 2, let base = load(args[1]) else {
    emit(["error": "usage: ocr page <image> | ocr crop <image> <rot> x y w h ..."])
    exit(1)
}

switch args[0] {
case "page":
    // Most photos are already upright once EXIF is applied, so stop at the first
    // rotation that shows a printed heading; fall back to the best-reading one.
    let anchors = ["tracking number", "group number", "magic square", "flowchart"]
    var best: (rot: Int, lines: [[String: Any]], score: Double) = (0, [], -1)
    var anchored = false
    for rot in [0, 1, 3, 2] {
        let lines = recognize(rotated(base, rot), maxSide: 2400)
        let text = lines.map { ($0["text"] as! String).lowercased() }.joined(separator: "\n")
        if anchors.contains(where: { text.contains($0) }) {
            best = (rot, lines, 0); anchored = true; break
        }
        let s = score(lines)
        if s > best.score { best = (rot, lines, s) }
    }
    emit(["rotation": best.rot, "anchored": anchored, "lines": best.lines])
case "crop":
    let rot = Int(args[2]) ?? 0
    let img = rotated(base, rot)
    let W = img.extent.width, H = img.extent.height
    let nums = args.dropFirst(3).compactMap { Double($0) }
    var crops: [[String: Any]] = []
    var i = 0
    while i + 3 < nums.count {
        let (x, y, w, h) = (nums[i], nums[i + 1], nums[i + 2], nums[i + 3])
        i += 4
        // CoreImage origin is bottom-left.
        let rect = CGRect(x: x * W, y: (1 - y - h) * H, width: w * W, height: h * H)
            .intersection(img.extent)
        var c = img.cropped(to: rect)
        c = c.transformed(by: CGAffineTransform(translationX: -rect.minX, y: -rect.minY))
        // Vision often skips a lone handwritten digit, so read each crop several ways
        // and let the caller vote.
        var variants: [[String: Any]] = []
        for (name, targetH, pad, boost, level) in [
            ("plain", 160.0, 0.0, false, VNRequestTextRecognitionLevel.accurate),
            ("padded", 160.0, 0.6, false, .accurate),
            ("contrast", 160.0, 0.6, true, .accurate),
            ("large", 400.0, 0.6, true, .accurate),
            ("fast", 160.0, 0.6, true, .fast),
        ] {
            var v = c
            if boost {
                v = v.applyingFilter("CIColorControls", parameters: [
                    kCIInputSaturationKey: 0, kCIInputContrastKey: 1.6, kCIInputBrightnessKey: 0.05])
            }
            let s = targetH / max(v.extent.height, 1)
            v = v.transformed(by: CGAffineTransform(scaleX: s, y: s))
            if pad > 0 {
                let e = v.extent
                let px = e.height * pad
                let white = CIImage(color: .white).cropped(to: e.insetBy(dx: -px, dy: -px))
                v = v.composited(over: white)
                v = v.transformed(by: CGAffineTransform(translationX: -v.extent.minX, y: -v.extent.minY))
            }
            if let dir = ProcessInfo.processInfo.environment["OCR_DUMP"],
               let cg = ctx.createCGImage(v, from: v.extent) {
                let u = URL(fileURLWithPath: dir).appendingPathComponent("crop\(crops.count)_\(name).png")
                if let dst = CGImageDestinationCreateWithURL(u as CFURL, "public.png" as CFString, 1, nil) {
                    CGImageDestinationAddImage(dst, cg, nil); CGImageDestinationFinalize(dst)
                }
            }
            variants.append(["variant": name, "lines": recognize(v, level: level)])
        }
        crops.append(["rect": [x, y, w, h], "variants": variants])
    }
    emit(["rotation": rot, "crops": crops])
case "save":
    // ocr save <image> <rotation> <out.png|.jpg> x y w h [maxSide] — upright crop,
    // at full resolution unless maxSide is given.
    let img = rotated(base, Int(args[2]) ?? 0)
    let W = img.extent.width, H = img.extent.height
    let n = args.dropFirst(4).compactMap { Double($0) }
    guard n.count >= 4 else { emit(["error": "save needs x y w h"]); exit(1) }
    let rect = CGRect(x: n[0] * W, y: (1 - n[1] - n[3]) * H, width: n[2] * W, height: n[3] * H)
        .intersection(img.extent).integral
    var c = img.cropped(to: rect)
    c = c.transformed(by: CGAffineTransform(translationX: -rect.minX, y: -rect.minY))
    if n.count >= 5, n[4] > 0 {
        let s = n[4] / max(c.extent.width, c.extent.height)
        if s < 1 { c = c.transformed(by: CGAffineTransform(scaleX: s, y: s)) }
    }
    let jpeg = args[3].lowercased().hasSuffix(".jpg") || args[3].lowercased().hasSuffix(".jpeg")
    guard let cg = ctx.createCGImage(c, from: c.extent),
          let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: args[3]) as CFURL,
                                                    (jpeg ? "public.jpeg" : "public.png") as CFString, 1, nil) else {
        emit(["error": "could not write \(args[3])"]); exit(1)
    }
    CGImageDestinationAddImage(dst, cg, jpeg ? [kCGImageDestinationLossyCompressionQuality: 0.85] as CFDictionary : nil)
    CGImageDestinationFinalize(dst)
    emit(["saved": args[3], "rotation": Int(args[2]) ?? 0])
default:
    emit(["error": "unknown mode \(args[0])"])
    exit(1)
}
