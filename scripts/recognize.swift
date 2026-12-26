import Foundation
import Vision
import ImageIO

struct Line: Encodable {
    let text: String
    let confidence: Float
    let rect: [CGFloat]
}

func recognize(_ path: String) throws -> [Line] {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["ko-KR", "en-US"]
    request.usesLanguageCorrection = true
    request.minimumTextHeight = 0.004
    let input = VNImageRequestHandler(url: URL(fileURLWithPath: path), options: [:])
    try input.perform([request])
    return (request.results ?? []).compactMap { observation in
        guard let value = observation.topCandidates(1).first else { return nil }
        let box = observation.boundingBox
        return Line(text: value.string, confidence: value.confidence,
                    rect: [box.minX, 1-box.maxY, box.width, box.height])
    }
}

func emit(_ name: String) throws {
    try autoreleasepool {
        let values = try recognize(name)
        let encoded = try JSONEncoder().encode(values)
        FileHandle.standardOutput.write(encoded)
        FileHandle.standardOutput.write(Data([10]))
    }
}

do {
    if CommandLine.arguments.count == 1 {
        while let name = readLine() { try emit(name) }
    } else {
        for name in CommandLine.arguments.dropFirst() { try emit(name) }
    }
} catch {
    FileHandle.standardError.write(Data("macOS Vision could not read the image: \(error)\n".utf8))
    exit(1)
}
