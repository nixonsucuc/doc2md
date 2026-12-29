import AppKit
import Observation
import SwiftUI

struct Outcome: Decodable {
    let markdown: String
    let pages: Int
    let lengthInTokens: Int
    let pagesReadByOcr: Int
    let diagramsDescribed: Int
    let diagramsReused: Int
    let diagramsUndescribed: Int
    let undescribedReason: String?
    let undescribedTokens: Int
    let tokens: Int
    let dailyBudget: Int
    let warnings: [String]

    var file: URL { URL(filePath: markdown) }
    var text: String? { try? String(contentsOf: file, encoding: .utf8) }
    var awaitsApproval: Bool { undescribedReason == "approval" }
    var unansweredWarnings: [String] { awaitsApproval ? Array(warnings.dropLast()) : warnings }

    var summary: String {
        let length = lengthInTokens.formatted(.number.precision(.significantDigits(1...2)))
        var facts = [counted(pages, "page"), "about \(length) tokens"]
        if pagesReadByOcr > 0 { facts.append("\(pagesReadByOcr) scanned") }
        let described = diagramsDescribed + diagramsReused
        if described > 0 { facts.append("\(counted(described, "diagram")) described") }
        if tokens > 0 { facts.append("\(tokens.formatted()) tokens used") }
        return facts.joined(separator: " · ")
    }
}

func counted(_ number: Int, _ noun: String) -> String {
    "\(number.formatted()) \(noun)\(number == 1 ? "" : "s")"
}

struct Preparation: Decodable {
    let preparing: Bool
}

struct Failure: Decodable, Error {
    let error: String
}

@MainActor @Observable
final class Job: Identifiable {
    enum State {
        case waiting
        case converting
        case preparing
        case finished(Outcome)
        case failed(String)
    }

    let source: URL
    let copiesWhenDone: Bool
    var state = State.waiting
    var wasCopied = false
    var approved = false
    var readsAsScan = false

    init(source: URL, copiesWhenDone: Bool = false) {
        self.source = source
        self.copiesWhenDone = copiesWhenDone
    }
}

@MainActor @Observable
final class Conversions {
    private(set) var jobs: [Job] = []
    var isTargeted = false
    var isChoosing = false
    var wasCopied = false
    var previewed: URL?
    var selection: Set<Job.ID> = []
    private var queue: [Job] = []
    private var isRunning = false
    private let preferences: PreferenceStore

    init(preferences: PreferenceStore) { self.preferences = preferences }

    var hasFinishedJobs: Bool { jobs.contains { !$0.isPending } }
    var converted: [Job] { jobs.filter { $0.outcome != nil } }

    func addClipboard(_ pasteboard: NSPasteboard = .general, copiesWhenDone: Bool = false) {
        guard let files = try? Clipboard.files(from: pasteboard), !files.isEmpty else { return NSSound.beep() }
        add(files, copiesWhenDone: copiesWhenDone)
    }

    func add(_ files: [URL], copiesWhenDone: Bool = false) {
        let added = files.filter { file in !jobs.contains { $0.source == file && $0.isPending } }
            .map { Job(source: $0, copiesWhenDone: copiesWhenDone) }
        jobs.removeAll { old in added.contains { $0.source == old.source } }
        jobs.insert(contentsOf: added, at: 0)
        queue += added
        start()
    }

    func approve(_ job: Job) {
        job.approved = true
        job.state = .waiting
        queue.append(job)
        start()
    }

    func readAsScan(_ job: Job) {
        job.readsAsScan = true
        job.state = .waiting
        queue.append(job)
        start()
    }

    func clear() { jobs.removeAll { !$0.isPending } }

    func remove(_ ids: Set<Job.ID>) { jobs.removeAll { ids.contains($0.id) && !$0.isPending } }

    func markdown(of ids: Set<Job.ID>) -> String? {
        let chosen = converted.filter { ids.contains($0.id) }
        guard chosen.count > 1 else { return chosen.first?.outcome?.text }
        return chosen.compactMap { job in
            job.outcome?.text.map { "<!-- file: \(job.source.lastPathComponent) -->\n\n\($0)" }
        }.joined(separator: "\n")
    }

    func copyAll() async {
        guard let text = markdown(of: Set(converted.map(\.id))) else { return }
        Clipboard.copy(text)
        wasCopied = true
        try? await Task.sleep(for: .seconds(1.5))
        wasCopied = false
    }

    func preview(_ ids: Set<Job.ID>) {
        previewed = converted.first { ids.contains($0.id) }?.outcome?.file
    }

    private func start() {
        guard !isRunning else { return }
        isRunning = true
        Task {
            while !queue.isEmpty {
                let job = queue.removeFirst()
                job.state = .converting
                do {
                    job.state = .finished(try await Engine.convert(
                        job.source, approved: job.approved, readsAsScan: job.readsAsScan, key: (preferences.service.keyVariable, preferences.apiKey)
                    ) { job.state = $0 ? .preparing : .converting })
                    if job.copiesWhenDone { Task { await job.copyMarkdown() } }
                } catch let failure as Failure {
                    job.state = .failed(failure.error)
                } catch {
                    job.state = .failed(error.localizedDescription)
                }
                preferences.refreshUsage()
            }
            isRunning = false
        }
    }
}

extension Job {
    var outcome: Outcome? {
        if case .finished(let outcome) = state { outcome } else { nil }
    }

    func copyMarkdown() async {
        guard let text = outcome?.text else { return }
        Clipboard.copy(text)
        wasCopied = true
        try? await Task.sleep(for: .seconds(1.5))
        wasCopied = false
    }

    var canReadAsScan: Bool { source.pathExtension.lowercased() == "pdf" && !readsAsScan }

    var isPending: Bool {
        switch state {
        case .waiting, .converting, .preparing: true
        case .finished, .failed: false
        }
    }
}

enum Engine {
    @concurrent
    static func convert(
        _ file: URL, approved: Bool, readsAsScan: Bool, key: (variable: String, value: String), onPreparing: @MainActor (Bool) -> Void
    ) async throws -> Outcome {
        let missingPart = Failure(error: "Part of doc2md is missing. Install it again.")
        guard let launcher = Bundle.main.url(forResource: "doc2md", withExtension: nil) else { throw missingPart }
        let process = Process()
        process.executableURL = launcher
        process.arguments = ["--json", "--progress"] + (approved ? ["--vision-ok"] : []) + (readsAsScan ? ["--as-scan"] : []) + ["--", file.path]

        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        environment[key.variable] = key.value
        process.environment = environment

        let output = Pipe()
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            throw missingPart
        }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        var data = Data()
        for try await byte in output.fileHandleForReading.bytes {
            data.append(byte)
            guard byte == UInt8(ascii: "\n"), let step = try? decoder.decode(Preparation.self, from: data) else { continue }
            await onPreparing(step.preparing)
            data.removeAll()
        }
        process.waitUntilExit()

        if let outcome = try? decoder.decode(Outcome.self, from: data) { return outcome }
        if let failure = try? decoder.decode(Failure.self, from: data) { throw failure }
        let shellCouldNotRunCommand: ClosedRange<Int32> = 126...127
        if shellCouldNotRunCommand.contains(process.terminationStatus) { throw missingPart }
        throw Failure(error: "Conversion stopped unexpectedly. Check that the file opens in another app, then try again.")
    }
}
