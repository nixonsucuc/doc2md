import AppKit
import SwiftUI

enum Clipboard {
    static func files(from pasteboard: NSPasteboard) throws -> [URL] {
        let onlyFiles: [NSPasteboard.ReadingOptionKey: Any] = [.urlReadingFileURLsOnly: true]
        if let files = pasteboard.readObjects(forClasses: [NSURL.self], options: onlyFiles) as? [URL], !files.isEmpty {
            return files
        }
        guard let (content, type) = content(of: pasteboard) else { return [] }
        let folder = URL.temporaryDirectory.appending(path: "doc2md clipboard")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd 'at' HH.mm.ss"
        let file = folder.appending(path: "Clipboard \(formatter.string(from: .now)).\(type)")
        try content.write(to: file)
        return [file]
    }

    private static func content(of pasteboard: NSPasteboard) -> (Data, String)? {
        if let text = pasteboard.string(forType: .string), !text.isEmpty {
            if let html = pasteboard.string(forType: .html) { return (Data("<meta charset=\"utf-8\">\(html)".utf8), "html") }
            if let rtf = pasteboard.data(forType: .rtf) { return (rtf, "rtf") }
            return (Data(text.utf8), "txt")
        }
        guard let image = NSImage(pasteboard: pasteboard)?.tiffRepresentation,
              let png = NSBitmapImageRep(data: image)?.representation(using: .png, properties: [:])
        else { return nil }
        return (png, "png")
    }

    static func copy(_ text: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
        AccessibilityNotification.Announcement("Copied").post()
    }
}
