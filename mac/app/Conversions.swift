import AppKit
import Observation
import SwiftUI

struct Outcome: Decodable {
    let markdown: String
    let pages: Int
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
        var facts = [counted(pages, "page")]
        if pagesReadByOcr > 0 { facts.append("\(pagesReadByOcr) scanned") }
        let described = diagramsDescribed + diagramsReused
        if described > 0 { facts.append("\(counted(described, "diagram")) described") }
        if tokens > 0 { facts.append("\(tokens.formatted()) tokens") }
        return facts.joined(separator: " · ")
    }
}

func counted(_ number: Int, _ noun: String) -> String {
    "\(number.formatted()) \(noun)\(number == 1 ? "" : "s")"
}

struct Failure: Decodable, Error {
    let error: String
}

@MainActor @Observable
final class Job: Identifiable {
    enum State {
        case waiting
        case converting
        case finished(Outcome)
        case failed(String)
    }

    let source: URL
    var state = State.waiting
    var wasCopied = false
    var approved = false

    init(source: URL) { self.source = source }
}

@MainActor @Observable
final class Conversions {
    private(set) var jobs: [Job] = []
    var isTargeted = false
    var isChoosing = false
    var selection: Set<Job.ID> = []
    private var queue: [Job] = []
    private var isRunning = false
    private let preferences: PreferenceStore

    init(preferences: PreferenceStore) { self.preferences = preferences }

    var hasFinishedJobs: Bool { jobs.contains { !$0.isPending } }

    func add(_ files: [URL]) {
        let added = files.filter { file in !jobs.contains { $0.source == file && $0.isPending } }.map(Job.init)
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

    func clear() { jobs.removeAll { !$0.isPending } }

    func remove(_ ids: Set<Job.ID>) { jobs.removeAll { ids.contains($0.id) && !$0.isPending } }

    func markdown(of ids: Set<Job.ID>) -> [String] {
        jobs.filter { ids.contains($0.id) }.compactMap { $0.outcome?.text }
    }

    private func start() {
        guard !isRunning else { return }
        isRunning = true
        Task {
            while !queue.isEmpty {
                let job = queue.removeFirst()
                job.state = .converting
                do {
                    job.state = .finished(try await Engine.convert(job.source, approved: job.approved, apiKey: preferences.apiKey))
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
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
        AccessibilityNotification.Announcement("Copied").post()
        wasCopied = true
        try? await Task.sleep(for: .seconds(1.5))
        wasCopied = false
    }

    var isPending: Bool {
        switch state {
        case .waiting, .converting: true
        case .finished, .failed: false
        }
    }
}

enum Engine {
    @concurrent
    static func convert(_ file: URL, approved: Bool, apiKey: String) async throws -> Outcome {
        let missingPart = Failure(error: "Part of doc2md is missing. Install it again.")
        guard let launcher = Bundle.main.url(forResource: "doc2md", withExtension: nil) else { throw missingPart }
        let process = Process()
        process.executableURL = launcher
        process.arguments = ["--json"] + (approved ? ["--vision-ok"] : []) + ["--", file.path]

        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        environment["GEMINI_API_KEY"] = apiKey
        process.environment = environment

        let output = Pipe()
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            throw missingPart
        }
        let data = try output.fileHandleForReading.readToEnd() ?? Data()
        process.waitUntilExit()

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        if let outcome = try? decoder.decode(Outcome.self, from: data) { return outcome }
        if let failure = try? decoder.decode(Failure.self, from: data) { throw failure }
        let shellCouldNotRunCommand: ClosedRange<Int32> = 126...127
        if shellCouldNotRunCommand.contains(process.terminationStatus) { throw missingPart }
        throw Failure(error: "Conversion stopped unexpectedly. Check that the file opens in another app, then try again.")
    }
}
