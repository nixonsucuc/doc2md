import Foundation
import Observation

struct Service: Hashable {
    let choice: String
    let name: String
    let address: String
    let keyVariable: String
    let isKnown: Bool

    var keysPage: URL? {
        switch choice {
        case "google": URL(string: "https://aistudio.google.com/apikey")
        case "openrouter": URL(string: "https://openrouter.ai/settings/keys")
        default: nil
        }
    }

    static let ownExample = "http://localhost:11434/v1"
    private static let ownKeyVariable = "DOC2MD_API_KEY"

    @MainActor static let known: [Service] = (PreferenceStore.defaults["services"] as! [String: [String: Any]]).map { choice, entry in
        Service(
            choice: choice, name: entry["name"] as! String, address: entry["address"] as! String,
            keyVariable: entry["key_variable"] as! String, isKnown: true
        )
    }.sorted { $0.name < $1.name }

    @MainActor static func find(_ choice: String) -> Service {
        known.first { $0.choice == choice } ?? Service(
            choice: choice, name: URL(string: choice)?.host() ?? "this service", address: choice,
            keyVariable: ownKeyVariable, isKnown: false
        )
    }
}

struct VisionModel: Hashable {
    let id: String
    let title: String
    var followsReleases: Bool { id.contains("-latest") }
}

@MainActor @Observable
final class ModelCatalog {
    private(set) var models: [VisionModel] = []

    private struct GoogleListing: Decodable {
        struct Entry: Decodable {
            let name: String
            let displayName: String?
            let inputTokenLimit: Int?
            let thinking: Bool?
            let supportedGenerationMethods: [String]?
            var isGeneralPurpose: Bool {
                thinking == true && (inputTokenLimit ?? 0) >= 1_000_000
                    && supportedGenerationMethods?.contains("batchGenerateContent") == true
            }
        }
        let models: [Entry]
    }

    private struct Listing: Decodable {
        struct Entry: Decodable {
            struct Architecture: Decodable { let inputModalities: [String]? }
            let id: String
            let name: String?
            let architecture: Architecture?
            var seesImages: Bool { architecture?.inputModalities?.contains("image") ?? true }
        }
        let data: [Entry]
    }

    func refresh(_ service: Service, apiKey: String) async {
        models = []
        let key = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !(service.isKnown && key.isEmpty), (try? await Task.sleep(for: .milliseconds(400))) != nil else { return }
        let listed = service.choice == "google" ? await googleModels(key) : await openModels(service, key)
        guard !Task.isCancelled else { return }
        models = listed.sorted {
            $0.followsReleases == $1.followsReleases
                ? $0.title.localizedStandardCompare($1.title) == .orderedDescending
                : $0.followsReleases
        }
    }

    private func googleModels(_ key: String) async -> [VisionModel] {
        let page = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"
        let listing: GoogleListing? = await fetch(page, header: ("x-goog-api-key", key))
        return (listing?.models ?? []).filter(\.isGeneralPurpose).map {
            let id = $0.name.replacing("models/", with: "")
            return VisionModel(id: id, title: $0.displayName ?? id)
        }
    }

    private func openModels(_ service: Service, _ key: String) async -> [VisionModel] {
        let listing: Listing? = await fetch("\(service.address)/models", header: key.isEmpty ? nil : ("Authorization", "Bearer \(key)"))
        let models = (listing?.data ?? []).filter(\.seesImages).map { VisionModel(id: $0.id, title: $0.name ?? $0.id) }
        return service.isKnown ? models.filter(\.followsReleases) : models
    }

    private func fetch<Answer: Decodable>(_ address: String, header: (name: String, value: String)?) async -> Answer? {
        guard let url = URL(string: address) else { return nil }
        var request = URLRequest(url: url)
        if let header { request.setValue(header.value, forHTTPHeaderField: header.name) }
        guard let (data, _) = try? await URLSession.shared.data(for: request) else { return nil }
        let decoder = JSONDecoder()
        if Answer.self == Listing.self { decoder.keyDecodingStrategy = .convertFromSnakeCase }
        return try? decoder.decode(Answer.self, from: data)
    }
}
