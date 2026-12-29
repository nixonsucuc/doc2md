import SwiftUI

@main
struct Doc2mdApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    var body: some Scene {
        Window("doc2md", id: "conversions") {
            ConversionsView(conversions: delegate.conversions)
        }
        .defaultSize(width: 520, height: 380)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Convert from Clipboard") { delegate.conversions.addClipboard() }.keyboardShortcut("n")
                Button("Add Files or Folders…") { delegate.conversions.isChoosing = true }.keyboardShortcut("o")
            }
        }

        Settings {
            SettingsView(store: delegate.preferences, catalog: delegate.catalog)
        }
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    let preferences = PreferenceStore()
    let catalog = ModelCatalog()
    lazy var conversions = Conversions(preferences: preferences)

    func applicationDidFinishLaunching(_ notification: Notification) { NSApp.servicesProvider = self }

    @objc func paste(_ sender: Any?) { conversions.addClipboard() }

    @objc func convertFiles(_ pasteboard: NSPasteboard, userData: String, error: AutoreleasingUnsafeMutablePointer<NSString>) {
        conversions.addClipboard(pasteboard)
    }

    @objc func copyAsMarkdown(_ pasteboard: NSPasteboard, userData: String, error: AutoreleasingUnsafeMutablePointer<NSString>) {
        conversions.addClipboard(pasteboard, copiesWhenDone: true)
    }

    func application(_ application: NSApplication, open urls: [URL]) { conversions.add(urls) }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}
