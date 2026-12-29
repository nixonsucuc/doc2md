import Foundation
import Vision

struct Line: Encodable {
    let text: String
    let box: [Double]
}

struct Table: Encodable {
    let box: [Double]
    let rows: [[String]]
}

struct Page: Encodable {
    let index: Int
    let lines: [Line]
    let tables: [Table]
}

let localeByTesseractCode = [
    "eng": "en-US", "spa": "es-ES", "fra": "fr-FR", "deu": "de-DE", "ita": "it-IT", "por": "pt-BR",
    "nld": "nl-NL", "chi_sim": "zh-Hans", "chi_tra": "zh-Hant", "jpn": "ja-JP", "kor": "ko-KR", "rus": "ru-RU",
]

struct Recognized {
    let text: String
    let box: CGRect

    init?(_ observation: VNRecognizedTextObservation) {
        guard let candidate = observation.topCandidates(1).first else { return nil }
        text = candidate.string
        box = observation.boundingBox
    }

    var center: CGPoint { CGPoint(x: box.midX, y: box.midY) }
}

struct Span {
    var low = CGFloat.infinity
    var high = -CGFloat.infinity

    mutating func include(_ start: CGFloat, _ end: CGFloat) {
        low = min(low, start)
        high = max(high, end)
    }

    var isEmpty: Bool { low > high }

    func distance(to value: CGFloat) -> CGFloat { max(low - value, value - high, 0) }
}

struct Grid {
    let box: CGRect
    private var structure: [[String]]
    private var recognized: [[[String]]]
    private var rows: [Span]
    private var columns: [Span]
    private var origins: [[(row: Int, column: Int)]]

    init(_ table: DocumentObservation.Container.Table) {
        let cells = table.rows.flatMap { $0 }
        let rowCount = (cells.map(\.rowRange.upperBound).max() ?? 0) + 1
        let columnCount = (cells.map(\.columnRange.upperBound).max() ?? 0) + 1
        box = table.boundingRegion.boundingBox.cgRect
        structure = Array(repeating: Array(repeating: "", count: columnCount), count: rowCount)
        recognized = Array(repeating: Array(repeating: [], count: columnCount), count: rowCount)
        rows = Array(repeating: Span(), count: rowCount)
        columns = Array(repeating: Span(), count: columnCount)
        origins = (0..<rowCount).map { row in (0..<columnCount).map { (row, $0) } }
        for cell in cells {
            let row = cell.rowRange.lowerBound, column = cell.columnRange.lowerBound
            for spannedRow in cell.rowRange {
                for spannedColumn in cell.columnRange { origins[spannedRow][spannedColumn] = (row, column) }
            }
            structure[row][column] = cell.content.text.transcript
            guard !structure[row][column].isEmpty else { continue }
            let cellBox = cell.content.boundingRegion.boundingBox.cgRect
            if cell.rowRange.count == 1 { rows[row].include(cellBox.minY, cellBox.maxY) }
            if cell.columnRange.count == 1 { columns[column].include(cellBox.minX, cellBox.maxX) }
        }
    }

    mutating func place(_ line: Recognized) {
        let crossed = columns.filter { !$0.isEmpty && line.box.minX < $0.low && $0.high < line.box.maxX }
        guard crossed.count < 2,
              let row = nearest(rows, to: line.center.y),
              let column = nearest(columns, to: line.center.x)
        else { return }
        let origin = origins[row][column]
        recognized[origin.row][origin.column].append(line.text)
    }

    var text: [[String]] {
        zip(structure, recognized).map { zip($0, $1).map { $1.isEmpty ? $0 : $1.joined(separator: " ") } }
    }

    private func nearest(_ spans: [Span], to value: CGFloat) -> Int? {
        spans.indices.min { spans[$0].distance(to: value) < spans[$1].distance(to: value) }
    }
}

func recognizeText(in url: URL, languages: [String]) throws -> [Recognized] {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = languages
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(url: url).perform([request])
    return (request.results ?? []).compactMap(Recognized.init)
}

func recognizeTables(in url: URL, languages: [String]) async throws -> [Grid] {
    var request = RecognizeDocumentsRequest()
    request.textRecognitionOptions.useLanguageCorrection = false
    request.textRecognitionOptions.recognitionLanguages = languages.map(Locale.Language.init(identifier:))
    return try await request.perform(on: url).flatMap(\.document.tables).map(Grid.init)
}

func read(_ path: String, index: Int, languages: [String]) async throws -> Page {
    let url = URL(fileURLWithPath: path)
    let lines = try recognizeText(in: url, languages: languages)
    var grids = lines.isEmpty ? [] : try await recognizeTables(in: url, languages: languages)
    for line in lines {
        if let grid = grids.firstIndex(where: { $0.box.contains(line.center) }) {
            grids[grid].place(line)
        }
    }
    return Page(
        index: index,
        lines: lines.map { Line(text: $0.text, box: corners($0.box)) },
        tables: grids.map { Table(box: corners($0.box), rows: $0.text) }
    )
}

func corners(_ box: CGRect) -> [Double] {
    [box.minX, box.minY, box.width, box.height].map(Double.init)
}

@main
struct Main {
    static func main() async {
        let arguments = CommandLine.arguments.dropFirst()
        guard let languages = arguments.first, arguments.count > 1 else {
            FileHandle.standardError.write(Data("usage: doc2md-ocr LANG[+LANG…] IMAGE…\n".utf8))
            exit(64)
        }
        let locales = languages.split(separator: "+").map {
            localeByTesseractCode[String($0)] ?? String($0)
        }
        for (index, path) in arguments.dropFirst().enumerated() {
            do {
                let json = try JSONEncoder().encode(try await read(path, index: index, languages: locales))
                FileHandle.standardOutput.write(json + Data("\n".utf8))
            } catch {
                FileHandle.standardError.write(Data("\(path): \(error.localizedDescription)\n".utf8))
            }
        }
    }
}
