// Calculator-only, read-only geometry and OCR. No pointer/keyboard routines.
import AppKit
import CoreGraphics
import Foundation
import Vision
func fail(_ msg:String) -> Never {fputs(msg+"\n",stderr);exit(1)}
if CommandLine.arguments.count == 3 && CommandLine.arguments[1] == "--ocr" {
    let url=URL(fileURLWithPath:CommandLine.arguments[2])
    let request=VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    do {
        try VNImageRequestHandler(url:url,options:[:]).perform([request])
        let rows=(request.results ?? []).compactMap{$0.topCandidates(1).first?.string}
        let data=try JSONSerialization.data(withJSONObject:rows)
        print(String(decoding:data,as:UTF8.self));exit(0)
    } catch {fail("local OCR failed")}
}
guard let app=NSWorkspace.shared.frontmostApplication,
      app.bundleIdentifier=="com.apple.calculator" else {fail("Calculator is not the foreground app; bring it forward")}
let pid=app.processIdentifier
guard let windows=CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],kCGNullWindowID) as? [[String:Any]] else {fail("window list unavailable")}
func rect(_ window:[String:Any])->CGRect? {
    guard let value=window[kCGWindowBounds as String] as? [String:Any] else{return nil}
    return CGRect(dictionaryRepresentation:value as CFDictionary)
}
let eligible=windows.enumerated().compactMap { (i,w) -> (Int,CGRect,[String:Any])? in
    guard w[kCGWindowOwnerPID as String] as? Int32 == pid,
          w[kCGWindowLayer as String] as? Int == 0,
          let r=rect(w),r.width>=150,r.height>=220 else{return nil}
    return (i,r,w)
}
guard let chosen=eligible.max(by:{$0.1.width*$0.1.height<$1.1.width*$1.1.height}) else{fail("Calculator main window unavailable")}
let r=chosen.1
for w in windows.prefix(chosen.0) {
    if w[kCGWindowLayer as String] as? Int == 0,
       w[kCGWindowOwnerPID as String] as? Int32 != pid,
       let overlap=rect(w),r.intersects(overlap) {fail("Calculator is covered by another window")}
}
let data=try JSONSerialization.data(withJSONObject:["x":r.minX,"y":r.minY,"width":r.width,"height":r.height,"pid":pid,"id":chosen.2[kCGWindowNumber as String] ?? 0])
print(String(decoding:data,as:UTF8.self))
