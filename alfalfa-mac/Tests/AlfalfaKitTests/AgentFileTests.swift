@testable import AlfalfaKit
import UniformTypeIdentifiers
import XCTest

/// Qué se puede hacer con un archivo que enlaza el agente. Un clic no ejecuta nada.
final class AgentFileTests: XCTestCase {

    // MARK: - Propiedades privadas

    private var folder = URL(fileURLWithPath: "/")
    private var binary: Data { Data([0, 1, 2, 0xFF, 0]) }

    // MARK: - Métodos públicos

    override func setUpWithError() throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("enlaces-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws {
        try FileManager.default.removeItem(at: folder)
    }

    func testDocumentsOfferTheWholeMenu() throws {
        let video = try file("v.mp4", binary)
        XCTAssertEqual(video.kind, .document(.mpeg4Movie))
        XCTAssertEqual(video.options, [.open, .openInDefault, .openWith, .saveAs, .copyPath, .reveal])
        for name in ["a.md", "a.txt", "a.json", "a.html", "a.csv", "a.swift"] {
            let text = try file(name, Data("hola ñ".utf8))
            guard case .document = text.kind else { XCTFail(name); continue }
            XCTAssertEqual(text.options, AgentFile.Option.allCases, name)
            XCTAssertEqual(text.text(), "hola ñ")
        }
        XCTAssertEqual(try file("a.png", binary).contents, .image)
        XCTAssertEqual(try file("a.docx", binary).options, video.options)
    }

    /// Scripts, accesos directos y perfiles: se leen en el editor de texto, no con su app.
    func testRunnableTextOpensInTheTextEditor() throws {
        for name in ["x.command", "x.sh", "x.py", "x.js", "x.tool", "x.terminal", "x.webloc", "x.inetloc",
                     "x.fileloc", "x.mobileconfig", "x.applescript", "x.bat", "Makefile", "x.ts", "x.toml"] {
            let script = try file(name, Data("echo hola".utf8))
            try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: script.url.path)
            XCTAssertEqual(AgentFile(script.url).kind, .plainText, name)
        }
        XCTAssertEqual(try file("vacío", Data()).kind, .plainText)
    }

    func testBinariesThatCouldRunAreNotOpened() throws {
        for name in ["x", "x.dmg", "x.pkg", "x.jar", "x.docm", "x.xlsm", "x.scpt", "x.command", "x.zip", "x.raro"] {
            let blocked = try file(name, binary)
            XCTAssertEqual(blocked.kind, .blocked, name)
            XCTAssertEqual(blocked.options, [.saveAs, .copyPath, .reveal], name)
        }
    }

    func testFoldersAppsAndMissingFiles() throws {
        for (name, kind) in [("docs", AgentFile.Kind.folder), ("X.app", .blocked), ("x.workflow", .blocked),
                             ("x.prefPane", .blocked)] {
            let url = folder.appendingPathComponent(name)
            try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
            XCTAssertEqual(AgentFile(url).kind, kind, name)
            XCTAssertFalse(AgentFile(url).options.contains(.saveAs))
        }
        let missing = AgentFile(folder.appendingPathComponent("no.txt"))
        XCTAssertEqual(missing.kind, .missing)
        XCTAssertEqual(missing.options, [.copyPath])
    }

    /// El nombre del enlace no engaña: cuenta el archivo al que apunta.
    func testDisguisedFiles() throws {
        let script = try file("x.command", Data("rm".utf8))
        let link = folder.appendingPathComponent("informe.pdf")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: script.url)
        XCTAssertEqual(AgentFile(link).kind, .plainText)
        XCTAssertEqual(AgentFile(link).target.lastPathComponent, "x.command")

        let alias = folder.appendingPathComponent("foto.png")
        try URL.writeBookmarkData(script.url.bookmarkData(options: .suitableForBookmarkFile), to: alias)
        XCTAssertEqual(AgentFile(alias).kind, .blocked)

        // Una tubería no se lee: se quedaría esperando.
        let pipe = folder.appendingPathComponent("tubo.txt")
        XCTAssertEqual(mkfifo(pipe.path, 0o600), 0)
        XCTAssertEqual(AgentFile(pipe).kind, .blocked)
    }

    func testOnlyReasonableTextIsCopied() throws {
        XCTAssertNil(try file("grande.txt", Data(repeating: 65, count: AgentFile.maximumCopy + 1)).contents)
        // Un carácter partido justo en el corte de 8 KB no lo convierte en binario.
        XCTAssertEqual(try file("corte.txt", Data(("a" + String(repeating: "ñ", count: 5000)).utf8)).contents, .text)
        XCTAssertNil(try file("pdf.pdf", Data("%PDF-1.4 hola".utf8)).contents)
    }

    func testSaveCopiesAndReplaces() throws {
        let source = try file("a.txt", Data("nuevo".utf8))
        let other = folder.appendingPathComponent("b.txt")
        try source.save(to: other)
        XCTAssertEqual(try String(contentsOf: other, encoding: .utf8), "nuevo")
        try Data("viejo".utf8).write(to: other)
        try source.save(to: other)
        XCTAssertEqual(try String(contentsOf: other, encoding: .utf8), "nuevo")
        // Sobre sí mismo, no se toca.
        try source.save(to: source.url)
        try source.save(to: folder.appendingPathComponent("A.TXT"))
        XCTAssertEqual(source.text(), "nuevo")
    }

    func testAppsOffered() {
        func offered(_ path: String, _ id: String = "x.y", roles: [String] = ["Editor"]) -> Bool {
            AgentFile.canOffer(app: URL(fileURLWithPath: path), bundleID: id, roles: roles,
                               folder: URL(fileURLWithPath: "/Users/ana/proyecto"))
        }
        XCTAssertTrue(offered("/System/Applications/TextEdit.app", "com.apple.TextEdit"))
        XCTAssertTrue(offered("/Users/ana/Xcodes/Xcode.app"))
        XCTAssertFalse(offered("/System/Applications/Utilities/Terminal.app", "com.apple.Terminal"))
        XCTAssertFalse(offered("/Applications/Otra.app", roles: ["Editor", "Shell"]))
        XCTAssertFalse(offered("/Users/ana/proyecto/build/Mala.app"))
        XCTAssertFalse(offered("/private/tmp/Mala.app"))
        XCTAssertFalse(offered("/Users/ana/.cache/Mala.app"))
        XCTAssertFalse(offered("/Applications/Xcode.app/Contents/Applications/Instruments.app"))
    }

    // MARK: - Métodos privados

    private func file(_ name: String, _ data: Data) throws -> AgentFile {
        let url = folder.appendingPathComponent(name)
        try data.write(to: url)
        return AgentFile(url)
    }
}
