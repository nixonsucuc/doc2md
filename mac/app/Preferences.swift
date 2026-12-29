import Foundation
import Observation

struct Preferences: Codable, Equatable {
    var ocrEngine: String
    var ocrLanguages: String
    var outputDir: String
    var visionDailyBudget: Int
    var visionEnabled: Bool
    var visionHardCap: Int
    var visionModel: String
    var visionTokensPerImage: Int
    var visionWarnThreshold: Int
}

@MainActor @Observable
final class PreferenceStore {
    static let folder = ProcessInfo.processInfo.environment["DOC2MD_HOME"].map { URL(filePath: $0) }
        ?? FileManager.default.homeDirectoryForCurrentUser.appending(path: ".config/doc2md")

    var preferences: Preferences { didSet { if preferences != oldValue { savePreferences() } } }
    var apiKey: String { didSet { if apiKey != oldValue { saveKey() } } }
    private(set) var tokensToday = 0
    private(set) var problem: String?

    private static let configFile = folder.appending(path: "config.json")
    private static let keyFile = folder.appending(path: "env")
    private static let usageFile = folder.appending(path: "usage.json")
    private static let keyPrefix = "GEMINI_API_KEY="

    init() {
        preferences = Self.loadPreferences()
        apiKey = Self.loadKey()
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

    private static func loadPreferences() -> Preferences {
        let defaults = object(at: Bundle.main.url(forResource: "defaults", withExtension: "json")!)
        let stored = object(at: configFile).filter { defaults.keys.contains($0.key) }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        func decode(_ values: [String: Any]) -> Preferences? {
            guard let data = try? JSONSerialization.data(withJSONObject: values) else { return nil }
            return try? decoder.decode(Preferences.self, from: data)
        }
        return decode(defaults.merging(stored) { $1 }) ?? decode(defaults)!
    }

    private func savePreferences() {
        write {
            let encoder = JSONEncoder()
            encoder.keyEncodingStrategy = .convertToSnakeCase
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
            try encoder.encode(preferences).write(to: Self.configFile, options: .atomic)
        }
    }

    private static func loadKey() -> String {
        let lines = (try? String(contentsOf: keyFile, encoding: .utf8))?.split(separator: "\n") ?? []
        let assignment = lines.last { $0.hasPrefix(keyPrefix) }
        return assignment?.dropFirst(keyPrefix.count).trimmingCharacters(in: CharacterSet(charactersIn: "\"' ")) ?? ""
    }

    private func saveKey() {
        write {
            let existing = (try? String(contentsOf: Self.keyFile, encoding: .utf8)) ?? ""
            var lines = existing.split(separator: "\n").map(String.init).filter { !$0.hasPrefix(Self.keyPrefix) }
            let key = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
            if !key.isEmpty { lines.append(Self.keyPrefix + key) }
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
            problem = "Could not save: \(error.localizedDescription)"
        }
    }
}
