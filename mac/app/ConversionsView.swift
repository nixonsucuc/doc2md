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
                    Text("PDF, Word, PowerPoint, EPUB, email, web pages and images become Markdown.")
                } actions: {
                    Button("Choose Files…") { conversions.isChoosing = true }
                        .buttonStyle(.glassProminent)
                        .controlSize(.large)
                }
            } else {
                List(conversions.jobs) { job in
                    JobRow(job: job) { conversions.approve(job) }
                }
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
            isPresented: $conversions.isChoosing, allowedContentTypes: [.item], allowsMultipleSelection: true
        ) { choice in
            if case .success(let files) = choice { conversions.add(files) }
        }
        .toolbar {
            ToolbarItemGroup {
                Button("Clear Finished", systemImage: "checklist.checked") { conversions.clear() }
                    .disabled(!conversions.hasFinishedJobs)
                Button("Add Files", systemImage: "plus") { conversions.isChoosing = true }
                SettingsLink { Label("Settings", systemImage: "gearshape") }
            }
        }
    }
}

struct JobRow: View {
    let job: Job
    let approve: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(nsImage: NSWorkspace.shared.icon(forFile: job.source.path))
                .resizable()
                .frame(width: 32, height: 32)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(job.source.lastPathComponent).fontWeight(.medium).lineLimit(1).truncationMode(.middle)
                status
            }
            Spacer(minLength: 8)
            actions
        }
        .padding(.vertical, 6)
    }

    @ViewBuilder private var status: some View {
        switch job.state {
        case .waiting:
            Text("Waiting").foregroundStyle(.secondary)
        case .converting:
            Text(job.approved ? "Describing diagrams…" : "Converting…").foregroundStyle(.secondary)
        case .failed(let message):
            Label(message, systemImage: "xmark.octagon").foregroundStyle(.red).textSelection(.enabled)
        case .finished(let outcome):
            Text(outcome.summary).foregroundStyle(.secondary)
            if outcome.awaitsApproval {
                Button(approvalTitle(outcome), action: approve).controlSize(.small).padding(.top, 2)
            } else {
                ForEach(outcome.warnings, id: \.self) { warning in
                    Label(warning, systemImage: "exclamationmark.triangle")
                        .font(.callout).foregroundStyle(.secondary)
                }
            }
        }
    }

    @ViewBuilder private var actions: some View {
        switch job.state {
        case .waiting, .failed:
            EmptyView()
        case .converting:
            ProgressView().controlSize(.small)
        case .finished(let outcome):
            HStack(spacing: 4) {
                Image(systemName: "line.3.horizontal")
                    .foregroundStyle(.tertiary)
                    .padding(.horizontal, 4)
                    .contentShape(.rect)
                    .draggable(outcome.file)
                    .help("Drag the Markdown file")
                    .accessibilityHidden(true)
                Button("Copy Markdown", systemImage: "document.on.document") { copy(outcome.file) }
                    .help("Copy the Markdown")
                Button("Show in Finder", systemImage: "folder") {
                    NSWorkspace.shared.activateFileViewerSelecting([outcome.file])
                }
                .help("Show in Finder")
            }
            .labelStyle(.iconOnly)
            .buttonStyle(.borderless)
        }
    }

    private func approvalTitle(_ outcome: Outcome) -> String {
        let share = Double(outcome.undescribedTokens) / Double(outcome.dailyBudget)
        return "Describe \(counted(outcome.diagramsUndescribed, "diagram")) for about "
            + "\(outcome.undescribedTokens.formatted()) tokens (\(share.formatted(.percent.precision(.fractionLength(0)))) of today)"
    }

    private func copy(_ file: URL) {
        guard let markdown = try? String(contentsOf: file, encoding: .utf8) else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(markdown, forType: .string)
    }
}
