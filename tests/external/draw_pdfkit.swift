// Draws pages with PDFKit, Apple's engine: draw_pdfkit FILE DPI PREFIX PAGE...
// Adapted from pdf-arena (MIT, Copyright (c) 2026 devruso and contributors).
import Foundation
import ImageIO
import PDFKit

let args = CommandLine.arguments
guard args.count >= 5, let dpi = Double(args[2]) else { exit(2) }
guard let doc = PDFDocument(url: URL(fileURLWithPath: args[1])) else { print("error open"); exit(1) }
for arg in args[4...] {
    guard let n = Int(arg), n >= 1, n <= doc.pageCount, let page = doc.page(at: n - 1) else { print("failed \(arg)"); continue }
    var box = page.bounds(for: .cropBox)
    if page.rotation % 180 != 0 { box = CGRect(x: 0, y: 0, width: box.height, height: box.width) }
    let scale = dpi / 72
    let w = max(1, Int((box.width * scale).rounded())), h = max(1, Int((box.height * scale).rounded()))
    guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                              space: CGColorSpace(name: CGColorSpace.sRGB)!,
                              bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { print("failed \(n)"); continue }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    ctx.scaleBy(x: scale, y: scale)
    page.draw(with: .cropBox, to: ctx)
    let url = URL(fileURLWithPath: "\(args[3])-\(n).png") as CFURL
    if let image = ctx.makeImage(), let out = CGImageDestinationCreateWithURL(url, "public.png" as CFString, 1, nil) {
        CGImageDestinationAddImage(out, image, nil)
        if CGImageDestinationFinalize(out) { continue }
    }
    print("failed \(n)")
}
