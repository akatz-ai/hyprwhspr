import AppKit
let dir = URL(fileURLWithPath:CommandLine.arguments[1])
try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
for base in [16,32,128,256,512] {
    for factor in [1,2] {
        let size = base*factor
        let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:size,pixelsHigh:size,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:bitmap)
        let t = NSAffineTransform()
        t.scale(by:CGFloat(size)/1024); t.concat()
        let shape = NSBezierPath(roundedRect:NSRect(x:72,y:72,width:880,height:880),xRadius:200,yRadius:200)
        NSGradient(starting:NSColor(red:0.13,green:0.23,blue:0.34,alpha:1),ending:NSColor(red:0.03,green:0.055,blue:0.14,alpha:1))!.draw(in:shape,angle:-80)
        for (i,h) in [132,300,500,360,244,422,158].enumerated() {
            (i < 4 ? NSColor(red:0.38,green:0.94,blue:0.83,alpha:1) : NSColor.white).setFill()
            NSBezierPath(roundedRect:NSRect(x:200+i*94,y:512-h/2,width:60,height:h),xRadius:30,yRadius:30).fill()
        }
        NSGraphicsContext.restoreGraphicsState()
        try bitmap.representation(using:.png,properties:[:])!.write(to:dir.appendingPathComponent("icon_\(base)x\(base)\(factor==2 ? "@2x" : "").png"))
    }
}
