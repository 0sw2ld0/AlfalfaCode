@testable import AlfalfaKit
import XCTest

/// A dónde lleva un enlace del agente: página web, archivo o nada. Cómo se abre el archivo, en AgentFileTests.
final class AgentLinksTests: XCTestCase {
    private let folder = URL(fileURLWithPath: "/tmp/proyecto", isDirectory: true)

    func testWebPagesOpen() {
        for text in ["https://alfalfacode.cuycoders.dev/", "http://ejemplo.org/a?b=1", "HTTPS://Ejemplo.org"] {
            let url = URL(string: text)!
            XCTAssertEqual(AgentLinks.action(for: url, folder: folder), .open(url), text)
        }
    }

    func testFilesAreResolvedInTheFolder() {
        let script = URL(string: "file:///tmp/proyecto/informe.command")!
        XCTAssertEqual(AgentLinks.action(for: script, folder: folder),
                       .file(URL(fileURLWithPath: "/tmp/proyecto/informe.command")))
        XCTAssertEqual(AgentLinks.action(for: URL(string: "docs/informe.md")!, folder: folder),
                       .file(URL(fileURLWithPath: "/tmp/proyecto/docs/informe.md")))
        XCTAssertEqual(AgentLinks.action(for: URL(string: "./a/../b.txt")!, folder: folder),
                       .file(URL(fileURLWithPath: "/tmp/proyecto/b.txt")))
    }

    func testOtherSchemesAreRefused() {
        for text in ["shortcuts://run-shortcut?name=Borrar", "x-apple.systempreferences:com.apple.preference",
                     "javascript:alert(1)", "vscode://file/etc/passwd", "ssh://host", "mailto:a@b.c",
                     "tel:123", "https://", "//ejemplo.org/x"] {
            XCTAssertEqual(AgentLinks.action(for: URL(string: text)!, folder: folder), .refuse, text)
        }
        XCTAssertEqual(AgentLinks.action(for: URL(string: "docs/x.md")!, folder: nil), .refuse)
    }

    func testLineSuffixesAreDropped() {
        let files: Set<String> = ["/tmp/proyecto/App.swift", "/tmp/proyecto/a/b.py", "/tmp/fuera/v.mp4",
                                  "/tmp/proyecto/hora 10:30", "/tmp/proyecto/Makefile"]
        for (text, path) in [("App.swift:12", "/tmp/proyecto/App.swift"),
                             ("App.swift:12:5", "/tmp/proyecto/App.swift"),
                             ("a/b.py:3-9", "/tmp/proyecto/a/b.py"), ("a/b.py#L3", "/tmp/proyecto/a/b.py"),
                             ("/tmp/proyecto/a/b.py:3", "/tmp/proyecto/a/b.py"),
                             ("Makefile:4", "/tmp/proyecto/Makefile"),
                             ("file:///tmp/proyecto/a/b.py:3#L3", "/tmp/proyecto/a/b.py"),
                             ("/tmp/fuera/v.mp4", "/tmp/fuera/v.mp4"),
                             ("/tmp/proyecto/hora%2010:30", "/tmp/proyecto/hora 10:30")] {
            XCTAssertEqual(AgentLinks.action(for: URL(string: text)!, folder: folder, exists: files.contains),
                           .file(URL(fileURLWithPath: path)), text)
        }
        // Un esquema de verdad con números no es un archivo si no está en la carpeta.
        XCTAssertEqual(AgentLinks.action(for: URL(string: "tel:123")!, folder: folder, exists: files.contains), .refuse)
    }

    func testHomeAndAccents() {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        XCTAssertEqual(AgentLinks.action(for: URL(string: "~/x.pdf")!, folder: folder),
                       .file(URL(fileURLWithPath: home + "/x.pdf")))
        let link = MarkdownText.inline("[ver](<cap%C3%ADtulo 1.mp4>)").runs.compactMap(\.link).first
        let path = "/tmp/proyecto/capítulo 1.mp4"
        XCTAssertEqual(link.map { AgentLinks.action(for: $0, folder: folder, exists: { $0 == path }) },
                       .file(URL(fileURLWithPath: path)))
    }

    func testMayBeFile() {
        for text in ["a.md", "/tmp/a.md", "file:///a", "App.swift:12"] {
            XCTAssertTrue(AgentLinks.mayBeFile(URL(string: text)!), text)
        }
        for text in ["https://a.org", "http://localhost:3000", "mailto:a@b.c"] {
            XCTAssertFalse(AgentLinks.mayBeFile(URL(string: text)!), text)
        }
    }
}
