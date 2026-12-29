import QuickLook
import SwiftUI
import UniformTypeIdentifiers

struct ConversionsView: View {
    @Bindable var conversions: Conversions

    var body: some View {
        Group {
            if conversions.jobs.isEmpty {
                ContentUnavailableView {
                    Label("Drop documents here", systemImage: "arrow.down.document")
                } description: {
                    Text("PDFs, scans, Word, Excel, PowerPoint, books, emails, web pages, photos, or a whole folder.")
                } actions: {
                    Button("Choose Files…") { conversions.isChoosing = true }
                        .buttonStyle(.glassProminent)
                        .controlSize(.large)
                    Button("Convert from Clipboard") { conversions.addClipboard() }
                        .buttonStyle(.link)
                }
            } else {
                List(conversions.jobs, selection: $conversions.selection) { job in
                    JobRow(
                        job: job, approve: { conversions.approve(job) }, remove: { conversions.remove([job.id]) },
                        preview: { conversions.preview([job.id]) }, readAsScan: { conversions.readAsScan(job) }
                    )
                }
                .onCopyCommand {
                    conversions.markdown(of: conversions.selection).map { [NSItemProvider(object: $0 as NSString)] } ?? []
                }
                .onKeyPress(.space) {
                    conversions.preview(conversions.selection)
                    return .handled
                }
                .quickLookPreview($conversions.previewed)
                .onDeleteCommand { conversions.remove(conversions.selection) }
                .listStyle(.inset)
                .animation(.default, value: conversions.jobs.map(\.id))
            }
        }
        .frame(minWidth: 420, maxWidth: .infinity, minHeight: 300, maxHeight: .infinity)
        .overlay {
            if conversions.isTargeted {
                RoundedRectangle(cornerRadius: 16)
                    .strokeBorder(.tint, lineWidth: 3)
                    .padding(8)
                    .allowsHitTesting(false)
            }
        }
        .dropDestination(for: URL.self) { files, _ in
            conversions.add(files)
            return !files.isEmpty
        } isTargeted: { conversions.isTargeted = $0 }
        .fileImporter(
            isPresented: $conversions.isChoosing, allowedContentTypes: [.item, .folder], allowsMultipleSelection: true
        ) { choice in
            if case .success(let files) = choice { conversions.add(files) }
        }
        .toolbar {
            ToolbarItemGroup {
                if conversions.converted.count > 1 {
                    Button(conversions.wasCopied ? "Copied" : "Copy All") { Task { await conversions.copyAll() } }
                        .help("Copy all converted files together, with each filename marked")
                }
                if conversions.hasFinishedJobs {
                    Button("Clear") { conversions.clear() }.help("Clear finished files from this list")
                }
                Button("Add Files", systemImage: "plus") { conversions.isChoosing = true }
                SettingsLink { Label("Settings", systemImage: "gearshape") }
            }
        }
    }
}

struct JobRow: View {
    let job: Job
    let approve: () -> Void
    let remove: () -> Void
    let preview: () -> Void
    let readAsScan: () -> Void

    var body: some View {
        if let outcome = job.outcome {
            row.draggable(outcome.file).contextMenu {
                Button("Copy Markdown", action: copy)
                Button("Preview", action: preview)
                Button("Open") { NSWorkspace.shared.open(outcome.file) }
                Button("Show in Finder") { reveal(outcome.file) }
                if job.canReadAsScan { Button("Text Looks Wrong? Read as Scan", action: readAsScan) }
                Divider()
                Button("Remove from List", action: remove)
            }
        } else {
            row
        }
    }

    private var name: String { job.source.lastPathComponent }

    private var row: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(nsImage: NSWorkspace.shared.icon(forFile: job.source.path))
                .resizable()
                .frame(width: 32, height: 32)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(name).fontWeight(.medium).lineLimit(1).truncationMode(.middle)
                    .alignmentGuide(.listRowSeparatorLeading) { $0[.leading] }
                status
            }
            Spacer(minLength: 8)
            actions
        }
        .padding(.vertical, 6)
        .contentShape(.rect)
    }

    @ViewBuilder private var status: some View {
        switch job.state {
        case .waiting:
            Text("Waiting").foregroundStyle(.secondary)
        case .converting:
            Text(job.approved ? "Describing diagrams…" : job.readsAsScan ? "Reading every page as a scan…" : "Converting…").foregroundStyle(.secondary)
        case .preparing:
            Text("macOS is preparing its text reader. This can take a few minutes the first time.").foregroundStyle(.secondary)
        case .failed(let message):
            Notice(message, systemImage: "xmark.octagon.fill", tint: .red)
        case .finished(let outcome):
            Text(outcome.summary).foregroundStyle(.secondary)
            if outcome.awaitsApproval {
                Text(cost(of: outcome)).font(.callout).foregroundStyle(.secondary)
                Button("Describe Diagrams", action: approve).controlSize(.small)
            }
            ForEach(outcome.unansweredWarnings, id: \.self) {
                Notice($0, systemImage: "exclamationmark.triangle.fill", tint: .orange)
            }
        }
    }

    @ViewBuilder private var actions: some View {
        switch job.state {
        case .waiting:
            EmptyView()
        case .converting, .preparing:
            ProgressView().controlSize(.small)
        case .failed:
            Button("Remove from List", systemImage: "xmark", action: remove)
                .labelStyle(.iconOnly)
                .buttonStyle(.borderless)
                .help("Remove from list")
                .accessibilityLabel("Remove \(name) from list")
        case .finished(let outcome):
            HStack(spacing: 8) {
                Button(action: copy) {
                    Label(job.wasCopied ? "Copied" : "Copy", systemImage: job.wasCopied ? "checkmark" : "document.on.document")
                        .contentTransition(.symbolEffect(.replace))
                        .frame(width: 64)
                        .alignmentGuide(.listRowSeparatorLeading) { _ in 0 }
                }
                .controlSize(.small)
                .help("Copy the Markdown, or drag the row into a chat")
                .accessibilityLabel("Copy Markdown of \(name)")
                Button("Show in Finder", systemImage: "folder") { reveal(outcome.file) }
                    .labelStyle(.iconOnly)
                    .buttonStyle(.borderless)
                    .help("Show in Finder")
                    .accessibilityLabel("Show \(name) in Finder")
            }
        }
    }

    private func cost(of outcome: Outcome) -> String {
        let share = Double(outcome.undescribedTokens) / Double(max(outcome.dailyBudget, 1))
        return "\(counted(outcome.diagramsUndescribed, "diagram")) left as \(outcome.diagramsUndescribed == 1 ? "an image" : "images"). "
            + "Describing \(outcome.diagramsUndescribed == 1 ? "it" : "them") takes about \(outcome.undescribedTokens.formatted()) tokens, "
            + "\(share.formatted(.percent.precision(.fractionLength(0)))) of your daily limit."
    }

    private func copy() { Task { await job.copyMarkdown() } }

    private func reveal(_ file: URL) { NSWorkspace.shared.activateFileViewerSelecting([file]) }
}

struct Notice: View {
    let message: String
    let systemImage: String
    let tint: Color

    init(_ message: String, systemImage: String, tint: Color) {
        self.message = message
        self.systemImage = systemImage
        self.tint = tint
    }

    var body: some View {
        Label {
            Text(message).textSelection(.enabled)
        } icon: {
            Image(systemName: systemImage).foregroundStyle(tint)
        }
        .font(.callout)
    }
}
