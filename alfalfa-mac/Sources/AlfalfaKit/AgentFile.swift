import Foundation
import UniformTypeIdentifiers

/// El archivo de un enlace del agente, visto justo antes de abrirlo o de enseñar su menú.
///
/// El enlace y el archivo los escribe el modelo. Por eso nunca se abre «con lo que diga el sistema»: se
/// abre con una app concreta y sólo si es un documento. Un script se abre para leerlo, en el editor de
/// texto; una app, un instalador o un acceso directo no se abren, sólo se enseñan en el Finder.
public struct AgentFile: Equatable, Sendable {

    // MARK: - Tipos

    public enum Kind: Equatable, Sendable {
        case missing
        case folder
        /// Se abre con la app predeterminada de su tipo.
        case document(UTType)
        /// Texto que otra app podría ejecutar, o de un tipo desconocido: en el editor de texto.
        case plainText
        /// Puede ejecutar algo o no se sabe qué es.
        case blocked
    }

    public enum Option: Equatable, CaseIterable {
        case open, openInDefault, openWith, saveAs, copyPath, copyContents, reveal
    }

    /// Qué se copia con «Copiar contenido del archivo».
    public enum Contents: Equatable, Sendable { case text, image }

    // MARK: - Constantes

    /// Más que esto no cabe con sentido en el portapapeles.
    public static let maximumCopy = 10_000_000

    /// Terminales y lanzadores: abrir un archivo con ellos puede ejecutarlo.
    private static let runners: Set<String> = [
        "com.apple.terminal", "com.googlecode.iterm2", "org.python.pythonlauncher", "com.apple.javalauncher",
        "com.mitchellh.ghostty", "net.kovidgoyal.kitty", "com.github.wez.wezterm", "dev.warp.warp-stable",
        "org.alacritty", "co.zeit.hyper", "com.apple.installer", "com.apple.automator-installer"
    ]

    /// Documentos que no son texto, imagen, audio ni vídeo. Sin los formatos con macros (docm, xlsm…).
    private static let documentExtensions: Set<String> = [
        "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "pages", "numbers", "key", "odt", "ods", "odp",
        "rtf", "epub"
    ]

    /// Texto cuya app predeterminada sólo lo enseña o lo edita.
    private static let textTypes: Set<String> = [
        "public.plain-text", "public.html", "public.xhtml", "public.json", "public.yaml", "public.xml",
        "public.css", "public.comma-separated-values-text", "public.tab-separated-values-text",
        "net.daringfireball.markdown", "com.apple.log"
    ]

    // MARK: - Propiedades

    /// La ruta del enlace: lo que se copia y se enseña.
    public let url: URL
    /// El archivo de verdad, sin enlaces simbólicos: `informe.pdf` puede apuntar a otra cosa.
    public let target: URL
    public let kind: Kind
    public let contents: Contents?

    /// Las opciones del menú, en su orden. Lo que no tiene sentido para el archivo no sale.
    public var options: [Option] {
        switch kind {
        case .missing: return [.copyPath]
        case .folder: return [.open, .copyPath, .reveal]
        case .document, .plainText:
            return Option.allCases.filter { $0 != .copyContents || contents != nil }
        case .blocked:
            return isRegular ? [.saveAs, .copyPath] + (contents == nil ? [] : [.copyContents]) + [.reveal]
                : [.copyPath, .reveal]
        }
    }

    // MARK: - Propiedades privadas

    private let isRegular: Bool

    // MARK: - Inicializadores

    public init(_ url: URL) {
        self.url = url
        let target = url.resolvingSymlinksInPath()
        self.target = target
        guard let values = try? target.resourceValues(forKeys: [.isDirectoryKey, .isPackageKey, .isRegularFileKey,
                                                                .isAliasFileKey, .fileSizeKey]) else {
            (kind, contents, isRegular) = (.missing, nil, false)
            return
        }
        if values.isDirectory == true {
            // Una app es una carpeta: abrirla la lanza.
            let package = values.isPackage == true || Self.isBundle(target)
            (kind, contents, isRegular) = (package ? .blocked : .folder, nil, false)
            return
        }
        // Un alias del Finder abre otro archivo; una tubería o un dispositivo ni siquiera se leen.
        guard values.isRegularFile == true, values.isAliasFile != true else {
            (kind, contents, isRegular) = (.blocked, nil, false)
            return
        }
        isRegular = true
        let readable = Self.looksLikeText(target)
        let type = UTType(filenameExtension: target.pathExtension)
        kind = Self.kind(type, extension: target.pathExtension.lowercased(), readable: readable)
        if (values.fileSize ?? 0) > Self.maximumCopy {
            contents = nil
        } else if readable {
            contents = .text
        } else {
            contents = type?.conforms(to: .image) == true ? .image : nil
        }
    }

    // MARK: - Métodos públicos

    /// El texto del archivo, para el portapapeles.
    public func text() -> String? {
        guard contents == .text, let data = try? Data(contentsOf: target) else { return nil }
        return String(data: data, encoding: .utf8)
    }

    /// Copia el archivo en `destination`. Si ya había uno (la persona aceptó sustituirlo), no se pierde hasta
    /// que la copia está entera.
    public func save(to destination: URL) throws {
        let manager = FileManager.default
        let final = destination.resolvingSymlinksInPath()
        guard final.path != target.path else { return }
        let staging = try manager.url(for: .itemReplacementDirectory, in: .userDomainMask,
                                      appropriateFor: final, create: true)
        defer { try? manager.removeItem(at: staging) }
        let copy = staging.appendingPathComponent(final.lastPathComponent)
        try manager.copyItem(at: target, to: copy)
        if manager.fileExists(atPath: final.path) {
            // «a.txt» y «A.TXT» son el mismo archivo en un disco que no distingue mayúsculas.
            let keys: Set<URLResourceKey> = [.fileResourceIdentifierKey]
            let old = try? final.resourceValues(forKeys: keys).fileResourceIdentifier
            let source = try? target.resourceValues(forKeys: keys).fileResourceIdentifier
            if let old, let source, old.isEqual(source) { return }
            _ = try manager.replaceItemAt(final, withItemAt: copy)
        } else {
            try manager.moveItem(at: copy, to: final)
        }
    }

    /// Si una app se puede ofrecer para abrir un archivo del agente: ni terminales ni lanzadores, ni apps que
    /// estén en la carpeta de la sesión o en las temporales (pudo crearlas él), ni copias internas.
    public static func canOffer(app: URL, bundleID: String?, roles: [String], folder: URL?) -> Bool {
        if let bundleID, runners.contains(bundleID.lowercased()) { return false }
        if roles.contains("Shell") { return false }
        let path = app.resolvingSymlinksInPath().path
        let parents = app.resolvingSymlinksInPath().deletingLastPathComponent().pathComponents
        if parents.contains(where: { $0.hasPrefix(".") || $0.hasSuffix(".app") }) { return false }
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        var excluded: [String] = [home + "/Library", "/tmp", "/private/tmp", "/var/folders", "/private/var/folders"]
        if let folder { excluded.append(folder.resolvingSymlinksInPath().path) }
        return !excluded.contains { path.hasPrefix($0 + "/") }
    }

    // MARK: - Métodos privados

    private static func kind(_ type: UTType?, extension ext: String, readable: Bool) -> Kind {
        guard let type else { return readable ? .plainText : .blocked }
        if type.conforms(to: .executable) || type.conforms(to: .script) { return readable ? .plainText : .blocked }
        let media = type.conforms(to: .image) || type.conforms(to: .audiovisualContent)
        // `main.ts` es TypeScript, aunque para macOS la extensión sea de vídeo. Un SVG sí es texto e imagen.
        if media { return readable && !type.conforms(to: .image) ? .plainText : .document(type) }
        if documentExtensions.contains(ext) { return .document(type) }
        if readable, textTypes.contains(type.identifier) || type.conforms(to: .sourceCode) { return .document(type) }
        // Accesos directos (.webloc), perfiles (.mobileconfig), ajustes de Terminal… son texto: se leen.
        return readable ? .plainText : .blocked
    }

    private static func isBundle(_ url: URL) -> Bool {
        guard let type = UTType(filenameExtension: url.pathExtension, conformingTo: .directory) else { return false }
        return type.conforms(to: .package) || type.conforms(to: .bundle)
    }

    /// Los primeros 8 KB son UTF-8 sin bytes nulos. Un carácter puede quedar partido al final.
    private static func looksLikeText(_ url: URL) -> Bool {
        guard let handle = try? FileHandle(forReadingFrom: url) else { return false }
        defer { try? handle.close() }
        guard let data = try? handle.read(upToCount: 8192) else { return (try? handle.seekToEnd()) == 0 }
        if data.contains(0) { return false }
        // Un PDF puede empezar como texto.
        if data.starts(with: Data("%PDF-".utf8)) { return false }
        let cuts = data.count == 8192 ? 0...3 : 0...0
        return cuts.contains { String(data: data.dropLast($0), encoding: .utf8) != nil }
    }
}
