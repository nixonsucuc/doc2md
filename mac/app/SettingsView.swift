import SwiftUI

struct SettingsView: View {
    @Bindable var store: PreferenceStore
    let catalog: ModelCatalog

    var body: some View {
        VStack(spacing: 0) {
            tabs
            if let problem = store.problem {
                Notice(problem, systemImage: "exclamationmark.triangle.fill", tint: .red).padding([.horizontal, .bottom])
            }
        }
        .frame(width: 520)
        .onAppear { store.refreshUsage() }
    }

    private var tabs: some View {
        TabView {
            Tab("General", systemImage: "gearshape") { GeneralSettings(store: store).frame(height: 145) }
            Tab("Diagrams", systemImage: "point.3.connected.trianglepath.dotted") {
                DiagramSettings(store: store, catalog: catalog).frame(height: 490)
            }
            Tab("Scans", systemImage: "text.viewfinder") { ScanSettings(store: store).frame(height: 330) }
        }
        .formStyle(.grouped)
    }
}

struct GeneralSettings: View {
    @Bindable var store: PreferenceStore
    @Environment(\.openURL) private var openURL

    var body: some View {
        Form {
            Section {
                LabeledContent("Save to") {
                    HStack {
                        Text((store.outputFolder.path as NSString).abbreviatingWithTildeInPath)
                            .lineLimit(1).truncationMode(.middle).help(store.outputFolder.path)
                        Button("Show in Finder", systemImage: "folder", action: showFolder)
                            .labelStyle(.iconOnly).buttonStyle(.borderless).help("Show in Finder")
                        Button("Choose…", action: chooseFolder)
                    }
                }
            } footer: {
                Text("Each document gets its own folder.")
            }
        }
    }

    private func showFolder() {
        try? FileManager.default.createDirectory(at: store.outputFolder, withIntermediateDirectories: true)
        openURL(store.outputFolder)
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
                Toggle("Describe diagrams", isOn: $store.preferences.visionEnabled)
                Toggle("Include pictures pasted into PDFs", isOn: $store.preferences.sendPastedPictures)
                    .disabled(!store.preferences.visionEnabled)
                Picker("Service", selection: choice) {
                    ForEach(Service.known, id: \.choice) { Text($0.name).tag($0.choice) }
                    Divider()
                    Text("Another service, or on this Mac").tag(own)
                }
                if !service.isKnown {
                    LabeledContent("Address") {
                        TextField("Address", value: $store.preferences.visionService, format: PlainText(), prompt: Text(Service.ownExample))
                            .labelsHidden()
                            .multilineTextAlignment(.trailing)
                            .frame(width: 280)
                    }
                }
                LabeledContent(service.isKnown ? "API key" : "API key (optional)") {
                    SecureField("API key", text: $store.apiKey, prompt: Text("Paste key"))
                        .labelsHidden()
                        .multilineTextAlignment(.trailing)
                        .frame(width: 240)
                }
                if !service.isKnown && catalog.models.isEmpty {
                    LabeledContent("Model") {
                        TextField("Model", value: $store.preferences.visionModel, format: PlainText(), prompt: Text("Name of a model that sees images"))
                            .labelsHidden()
                            .multilineTextAlignment(.trailing)
                            .frame(width: 280)
                    }
                } else {
                    Picker("Model", selection: $store.preferences.visionModel) {
                        Text(service.isKnown ? "Recommended" : "Choose a model").tag("")
                        if !models.isEmpty { Divider() }
                        ForEach(models, id: \.self) { Text(title(of: $0)).tag($0) }
                    }
                }
            } footer: {
                HStack {
                    Text(whereDiagramsGo)
                    Spacer()
                    if let page = service.keysPage { Link("Get an API key", destination: page) }
                }
            }
            Section {
                NumberRow("Ask first above", unit: "diagrams", value: $store.preferences.visionWarnThreshold, range: Preferences.warnThresholds, step: 1)
                NumberRow("Document limit", unit: "diagrams", value: $store.preferences.visionHardCap, range: Preferences.hardCaps, step: 1)
                NumberRow("Daily limit", unit: "tokens", value: $store.preferences.visionDailyBudget, range: Preferences.dailyBudgets, step: 10_000)
                ProgressView(value: min(share, 1)) {
                    Text("Used today")
                } currentValueLabel: {
                    Text("\(store.tokensToday.formatted()) tokens (\(share.formatted(.percent.precision(.fractionLength(0)))) of daily limit)")
                }
            }
            .disabled(!store.preferences.visionEnabled)
        }
        .task(id: [service.choice, store.apiKey]) { await catalog.refresh(service, apiKey: store.apiKey) }
    }

    private let own = "own"

    private var service: Service { store.service }

    private var whereDiagramsGo: String {
        if service.isKnown && store.apiKey.isEmpty { return "Without a key, nothing is sent and diagrams stay as images." }
        if service.name == "localhost" { return "Diagrams are described on this Mac. Nothing is sent online." }
        return "Only images that look like diagrams go to \(service.name)."
    }

    private var choice: Binding<String> {
        Binding(
            get: { service.isKnown ? service.choice : own },
            set: {
                store.preferences.visionService = $0 == own ? Service.ownExample : $0
                store.preferences.visionModel = ""
            }
        )
    }

    private var models: [String] {
        let listed = catalog.models.map(\.id)
        let current = store.preferences.visionModel
        return listed.contains(current) || current.isEmpty ? listed : [current] + listed
    }

    private func title(of model: String) -> String {
        catalog.models.first { $0.id == model }?.title ?? model
    }

    private var share: Double {
        Double(store.tokensToday) / Double(max(store.preferences.visionDailyBudget, 1))
    }
}

struct PlainText: ParseableFormatStyle {
    struct Strategy: ParseStrategy {
        func parse(_ value: String) -> String { value.trimmingCharacters(in: .whitespacesAndNewlines) }
    }

    var parseStrategy: Strategy { Strategy() }
    func format(_ value: String) -> String { value }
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
                Text(unit).foregroundStyle(.secondary).frame(width: 64, alignment: .leading).accessibilityHidden(true)
            }
            .accessibilityElement(children: .contain)
            .accessibilityLabel("\(title), \(unit)")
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
                Picker("Read scans with", selection: $store.preferences.ocrEngine) {
                    Text("Best available").tag("auto")
                    Text("Apple Vision").tag("vision")
                    Text("Tesseract").tag("tesseract")
                }
            } footer: {
                Text("Apple Vision reads text and tables. Tesseract reads text only.")
            }
            Section("Languages") {
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], alignment: .leading, spacing: 10) {
                    ForEach(languages, id: \.code) { language in
                        Toggle(language.name, isOn: selection(of: language.code))
                            .toggleStyle(.checkbox)
                            .disabled(selected == [language.code])
                    }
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
