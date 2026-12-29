import Foundation
import Observation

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
    var awaitsApproval: Bool { undescribedReason == "approval" }
    var unansweredWarnings: [String] { awaitsApproval ? Array(warnings.dropLast()) : warnings }

    var summary: String {
        var facts = [counted(pages, "page")]
        if pagesReadByOcr > 0 { facts.append("\(pagesReadByOcr) read by OCR") }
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
    var approved = false

    init(source: URL) { self.source = source }
}

@MainActor @Observable
final class Conversions {
    private(set) var jobs: [Job] = []
    var isTargeted = false
    var isChoosing = false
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
        let process = Process()
        process.executableURL = URL(filePath: Bundle.main.object(forInfoDictionaryKey: "Doc2mdExecutable") as! String)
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
            throw Failure(error: "doc2md is not where it was. Install it again, then run mac/build.sh.")
        }
        let data = try output.fileHandleForReading.readToEnd() ?? Data()
        process.waitUntilExit()

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        if let outcome = try? decoder.decode(Outcome.self, from: data) { return outcome }
        if let failure = try? decoder.decode(Failure.self, from: data) { throw failure }
        throw Failure(error: "doc2md stopped unexpectedly. Run it in Terminal to see why.")
    }
}
