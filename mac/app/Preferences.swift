import Foundation
import Observation

struct Preferences: Codable, Equatable {
    var ocrEngine: String
    var ocrLanguages: String
    var outputDir: String
    var sendPastedPictures: Bool
    var visionDailyBudget: Int
    var visionEnabled: Bool
    var visionHardCap: Int
    var visionModel: String
    var visionService: String
    var visionWarnThreshold: Int

    static let engines = Set(["auto", "vision", "tesseract"])
    static let warnThresholds = 0...500
    static let hardCaps = 1...500
    static let dailyBudgets = 1...100_000_000

    var isValid: Bool {
        Self.engines.contains(ocrEngine)
            && Self.warnThresholds.contains(visionWarnThreshold)
            && Self.hardCaps.contains(visionHardCap)
            && Self.dailyBudgets.contains(visionDailyBudget)
            && ![ocrLanguages, outputDir].contains { $0.allSatisfy(\.isWhitespace) }
    }
}

@MainActor @Observable
final class PreferenceStore {
    static let folder = ProcessInfo.processInfo.environment["DOC2MD_HOME"].map { URL(filePath: $0) }
        ?? FileManager.default.homeDirectoryForCurrentUser.appending(path: ".config/doc2md")

    var preferences: Preferences { didSet { if preferences != oldValue { savePreferences() } } }
    var service: Service { Service.find(preferences.visionService) }
    var apiKey: String {
        get { keys[service.keyVariable] ?? "" }
        set {
            guard newValue != apiKey else { return }
            keys[service.keyVariable] = newValue
            saveKey(newValue, as: service.keyVariable)
        }
    }
    private var keys: [String: String]
    private(set) var tokensToday = 0
    private(set) var problem: String?

    private static let configFile = folder.appending(path: "config.json")
    private static let keyFile = folder.appending(path: "env")
    private static let usageFile = folder.appending(path: "usage.json")

    init() {
        preferences = Self.loadPreferences()
        keys = Self.loadKeys()
        refreshUsage()
    }

    var outputFolder: URL {
        URL(filePath: (preferences.outputDir as NSString).expandingTildeInPath, directoryHint: .isDirectory)
    }

    func refreshUsage() {
        let usage = Self.object(at: Self.usageFile)
        let today = Date.now.formatted(Date.VerbatimFormatStyle(
            format: "\(year: .defaultDigits)-\(month: .twoDigits)-\(day: .twoDigits)",
            timeZone: .current, calendar: Calendar(identifier: .gregorian)
        ))
        tokensToday = usage["date"] as? String == today ? usage["tokens"] as? Int ?? 0 : 0
    }

    private static func object(at url: URL) -> [String: Any] {
        guard let data = try? Data(contentsOf: url) else { return [:] }
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    }

    static let defaults = object(at: Bundle.main.url(forResource: "defaults", withExtension: "json")!)

    private static func decode(_ values: [String: Any]) -> Preferences? {
        guard let data = try? JSONSerialization.data(withJSONObject: values) else { return nil }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try? decoder.decode(Preferences.self, from: data)
    }

    private static func loadPreferences() -> Preferences {
        let values = object(at: configFile).reduce(into: defaults) { accepted, entry in
            guard accepted[entry.key] != nil else { return }
            let candidate = accepted.merging([entry.key: entry.value]) { $1 }
            if decode(candidate)?.isValid == true { accepted = candidate }
        }
        return decode(values)!
    }

    private func savePreferences() {
        write {
            let encoder = JSONEncoder()
            encoder.keyEncodingStrategy = .convertToSnakeCase
            let values = try JSONSerialization.jsonObject(with: encoder.encode(preferences)) as! [String: NSObject]
            let changed = values.filter { $1 != Self.defaults[$0] as? NSObject }
            try JSONSerialization.data(withJSONObject: changed, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
                .write(to: Self.configFile, options: .atomic)
        }
    }

    private static func loadKeys() -> [String: String] {
        let lines = (try? String(contentsOf: keyFile, encoding: .utf8))?.split(separator: "\n") ?? []
        return lines.reduce(into: [:]) { keys, line in
            let parts = line.split(separator: "=", maxSplits: 1).map(String.init)
            if parts.count == 2 { keys[parts[0]] = parts[1].trimmingCharacters(in: CharacterSet(charactersIn: "\"' ")) }
        }
    }

    private func saveKey(_ value: String, as variable: String) {
        write {
            let existing = (try? String(contentsOf: Self.keyFile, encoding: .utf8)) ?? ""
            var lines = existing.split(separator: "\n").map(String.init).filter { !$0.hasPrefix("\(variable)=") }
            let key = value.trimmingCharacters(in: .whitespacesAndNewlines)
            if !key.isEmpty { lines.append("\(variable)=\(key)") }
            let content = Data((lines.joined(separator: "\n") + "\n").utf8)
            let staged = Self.keyFile.appendingPathExtension("new")
            try? FileManager.default.removeItem(at: staged)
            guard FileManager.default.createFile(
                atPath: staged.path, contents: content, attributes: [.posixPermissions: 0o600]
            ) else { throw CocoaError(.fileWriteUnknown) }
            _ = try FileManager.default.replaceItemAt(Self.keyFile, withItemAt: staged, options: .usingNewMetadataOnly)
        }
    }

    private func write(_ change: () throws -> Void) {
        do {
            try FileManager.default.createDirectory(at: Self.folder, withIntermediateDirectories: true)
            try change()
            problem = nil
        } catch {
            problem = "Could not save settings: \(error.localizedDescription). Check permissions for ~/.config/doc2md."
        }
    }
}
