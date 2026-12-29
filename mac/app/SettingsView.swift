import SwiftUI

struct SettingsView: View {
    @Bindable var store: PreferenceStore
    let catalog: ModelCatalog

    var body: some View {
        TabView {
            Tab("General", systemImage: "gearshape") { GeneralSettings(store: store).frame(height: 170) }
            Tab("Diagrams", systemImage: "point.3.connected.trianglepath.dotted") {
                DiagramSettings(store: store, catalog: catalog).frame(height: 400)
            }
            Tab("Scans", systemImage: "text.viewfinder") { ScanSettings(store: store).frame(height: 400) }
        }
        .formStyle(.grouped)
        .frame(width: 520)
        .safeAreaInset(edge: .bottom) {
            if let problem = store.problem {
                Label(problem, systemImage: "exclamationmark.triangle").foregroundStyle(.red).padding()
            }
        }
        .onAppear { store.refreshUsage() }
    }
}

struct GeneralSettings: View {
    @Bindable var store: PreferenceStore
    @Environment(\.openURL) private var openURL

    var body: some View {
        Form {
            Section {
                LabeledContent("Save to") {
                    Text(store.outputFolder.path(percentEncoded: false).replacing(NSHomeDirectory(), with: "~"))
                        .lineLimit(1).truncationMode(.middle)
                }
                HStack {
                    Spacer()
                    Button("Show in Finder") { openURL(store.outputFolder) }
                        .disabled(!FileManager.default.fileExists(atPath: store.outputFolder.path))
                    Button("Choose…", action: chooseFolder)
                }
            } footer: {
                Text("Each document gets its own folder.")
            }
        }
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.directoryURL = store.outputFolder
        if panel.runModal() == .OK, let folder = panel.url { store.preferences.outputDir = folder.path }
    }
}

struct DiagramSettings: View {
    @Bindable var store: PreferenceStore
    let catalog: ModelCatalog

    var body: some View {
        Form {
            Section {
                Toggle("Describe diagrams with Gemini", isOn: $store.preferences.visionEnabled)
                LabeledContent("API key") {
                    SecureField("API key", text: $store.apiKey, prompt: Text("None"))
                        .labelsHidden()
                        .multilineTextAlignment(.trailing)
                        .frame(width: 240)
                }
                Picker("Model", selection: $store.preferences.visionModel) {
                    Text("Latest Flash-Lite (recommended)").tag(PreferenceStore.recommendedModel)
                    Divider()
                    ForEach(otherModels, id: \.self) { Text(title(of: $0)).tag($0) }
                }
            } footer: {
                HStack {
                    Text("Only diagrams are sent. Photos and scanned pages never are.")
                    Spacer()
                    Link("Get a key", destination: URL(string: "https://aistudio.google.com/apikey")!)
                }
            }
            Section {
                NumberRow("Ask first above", unit: "diagrams", value: $store.preferences.visionWarnThreshold, range: 0...500, step: 5)
                NumberRow("Limit per document", unit: "diagrams", value: $store.preferences.visionHardCap, range: 1...500, step: 5)
                NumberRow("Limit per day", unit: "tokens", value: $store.preferences.visionDailyBudget, range: 10_000...100_000_000, step: 10_000)
                ProgressView(value: min(share, 1)) {
                    Text("Used today")
                } currentValueLabel: {
                    Text("\(store.tokensToday.formatted()) tokens, \(share.formatted(.percent.precision(.fractionLength(0))))")
                }
            }
            .disabled(!store.preferences.visionEnabled)
        }
        .task(id: store.apiKey) { await catalog.refresh(apiKey: store.apiKey) }
    }

    private var otherModels: [String] {
        let listed = catalog.models.map(\.id).filter { $0 != PreferenceStore.recommendedModel }
        let current = store.preferences.visionModel
        return listed.contains(current) || current == PreferenceStore.recommendedModel ? listed : [current] + listed
    }

    private func title(of model: String) -> String {
        catalog.models.first { $0.id == model }?.title ?? model
    }

    private var share: Double {
        Double(store.tokensToday) / Double(max(store.preferences.visionDailyBudget, 1))
    }
}

struct NumberRow: View {
    let title: String
    let unit: String
    @Binding var value: Int
    let range: ClosedRange<Int>
    let step: Int

    init(_ title: String, unit: String, value: Binding<Int>, range: ClosedRange<Int>, step: Int) {
        self.title = title
        self.unit = unit
        self.range = range
        self.step = step
        _value = Binding(
            get: { value.wrappedValue },
            set: { value.wrappedValue = min(max($0, range.lowerBound), range.upperBound) }
        )
    }

    var body: some View {
        LabeledContent(title) {
            HStack(spacing: 6) {
                TextField(title, value: $value, format: .number)
                    .labelsHidden()
                    .multilineTextAlignment(.trailing)
                    .monospacedDigit()
                    .frame(width: 100)
                Stepper(title, value: $value, in: range, step: step).labelsHidden()
                Text(unit).foregroundStyle(.secondary).frame(width: 64, alignment: .leading)
            }
        }
    }
}

struct ScanSettings: View {
    @Bindable var store: PreferenceStore

    private static let codes = [
        "eng": "en", "spa": "es", "fra": "fr", "deu": "de", "ita": "it", "por": "pt", "nld": "nl",
        "chi_sim": "zh-Hans", "chi_tra": "zh-Hant", "jpn": "ja", "kor": "ko", "rus": "ru",
    ]

    var body: some View {
        Form {
            Section {
                Picker("Read with", selection: $store.preferences.ocrEngine) {
                    Text("Best available").tag("auto")
                    Text("Apple Vision").tag("vision")
                    Text("Tesseract").tag("tesseract")
                }
            } footer: {
                Text("Apple Vision also rebuilds tables. Tesseract is the fallback.")
            }
            Section("Languages") {
                ForEach(languages, id: \.code) { language in
                    Toggle(language.name, isOn: selection(of: language.code))
                        .disabled(selected == [language.code])
                }
            }
        }
    }

    private var languages: [(code: String, name: String)] {
        let known = Self.codes.map { (code: $0, name: Locale.current.localizedString(forIdentifier: $1) ?? $0) }
        let others = selected.filter { Self.codes[$0] == nil }.map { (code: $0, name: $0) }
        return (known + others).sorted { $0.name < $1.name }
    }

    private var selected: [String] {
        store.preferences.ocrLanguages.split(separator: "+").map(String.init)
    }

    private func selection(of code: String) -> Binding<Bool> {
        Binding {
            selected.contains(code)
        } set: { isOn in
            let codes = selected.filter { $0 != code } + (isOn ? [code] : [])
            store.preferences.ocrLanguages = codes.joined(separator: "+")
        }
    }
}
