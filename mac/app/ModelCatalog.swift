import Foundation
import Observation

struct VisionModel: Decodable, Hashable {
    let name: String
    let displayName: String?
    let inputTokenLimit: Int?
    let thinking: Bool?
    let supportedGenerationMethods: [String]?

    var id: String { name.replacing("models/", with: "") }
    var title: String { displayName ?? id }
    var followsReleases: Bool { id.hasSuffix("-latest") }
    var isGeneralPurpose: Bool {
        thinking == true && (inputTokenLimit ?? 0) >= 1_000_000
            && supportedGenerationMethods?.contains("batchGenerateContent") == true
    }
}

@MainActor @Observable
final class ModelCatalog {
    private(set) var models: [VisionModel] = []

    private struct Listing: Decodable { let models: [VisionModel] }

    func refresh(apiKey: String) async {
        let key = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if key.isEmpty { models = [] }
        guard !key.isEmpty, (try? await Task.sleep(for: .milliseconds(400))) != nil else { return }
        var request = URLRequest(url: URL(string: "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000")!)
        request.setValue(key, forHTTPHeaderField: "x-goog-api-key")
        guard let (data, _) = try? await URLSession.shared.data(for: request) else { return }
        let listed = (try? JSONDecoder().decode(Listing.self, from: data))?.models ?? []
        models = listed.filter(\.isGeneralPurpose).sorted {
            $0.followsReleases == $1.followsReleases
                ? $0.title.localizedStandardCompare($1.title) == .orderedDescending
                : $0.followsReleases
        }
    }
}
