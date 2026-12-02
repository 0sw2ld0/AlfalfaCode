import Foundation

/// Qué hace un clic en un enlace del texto del agente.
///
/// Antes se abría con el manejador del sistema, fuera cual fuera su esquema: el agente podía crear
/// `informe.command` y responder «[Abrir el informe](file:///…/informe.command)», y un clic lo
/// ejecutaba en Terminal, fuera del sandbox. Igual con `shortcuts://…` u otra app.
public enum AgentLinkAction: Equatable {
    /// Una página web: se abre en el navegador.
    case open(URL)
    /// Un archivo o carpeta. Cómo se abre, y si se abre, lo decide `AgentFile`.
    case file(URL)
    /// Cualquier otro esquema: no se abre.
    case refuse
}

public enum AgentLinks {

    // MARK: - Métodos públicos

    /// `exists` sólo decide si `:12` es el número de línea o parte del nombre.
    public static func action(for url: URL, folder: URL?,
                              exists: (String) -> Bool = { FileManager.default.fileExists(atPath: $0) })
        -> AgentLinkAction {
        switch url.scheme?.lowercased() {
        case "http", "https":
            return url.host?.isEmpty == false ? .open(url) : .refuse
        case "file":
            let path = url.standardizedFileURL.path
            return path.isEmpty ? .refuse : .file(locate(URL(fileURLWithPath: path), exists: exists))
        case nil:
            // Un enlace relativo (`[informe](docs/informe.md)`): se busca en la carpeta de la sesión.
            guard let file = local(url.relativeString, folder: folder) else { return .refuse }
            return .file(locate(file, exists: exists))
        default:
            // `App.swift:12` se lee como una dirección de esquema «App.swift»: sólo es un archivo si lo que
            // sigue es una línea y el archivo está en la carpeta (`tel:123` sigue sin abrirse).
            let text = url.absoluteString
            guard withoutLine(text) != nil, let file = local(text, folder: folder) else { return .refuse }
            let located = locate(file, exists: exists)
            return exists(located.path) ? .file(located) : .refuse
        }
    }

    /// Si un enlace puede llevar a un archivo, sin mirar el disco (se pregunta al pintar).
    public static func mayBeFile(_ url: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased() else { return true }
        return scheme == "file" || withoutLine(url.absoluteString) != nil && !["http", "https"].contains(scheme)
    }

    // MARK: - Métodos privados

    /// La ruta de un enlace sin esquema: absoluta, `~/` o relativa a la carpeta de la sesión.
    private static func local(_ text: String, folder: URL?) -> URL? {
        // `#L12` es la línea; un `#` del nombre llega codificado (%23).
        let raw = text.prefix { $0 != "#" }
        guard let folder, !raw.isEmpty, !raw.hasPrefix("//") else { return nil }
        let path = String(raw).removingPercentEncoding ?? String(raw)
        if path.hasPrefix("/") { return URL(fileURLWithPath: path).standardizedFileURL }
        if path.hasPrefix("~/") {
            return URL(fileURLWithPath: NSString(string: path).expandingTildeInPath).standardizedFileURL
        }
        return folder.appendingPathComponent(path).standardizedFileURL
    }

    /// El archivo tal cual si existe; si no, sin su `:línea` o sin una segunda codificación: con una tilde o un
    /// espacio sin codificar, Foundation vuelve a codificar los `%` que ya había en el enlace.
    private static func locate(_ file: URL, exists: (String) -> Bool) -> URL {
        let path = file.path
        let decoded = path.removingPercentEncoding
        let candidates = [path, withoutLine(path), decoded, decoded.flatMap(withoutLine)].compactMap { $0 }
        let found = candidates.first(where: exists) ?? withoutLine(path) ?? path
        return URL(fileURLWithPath: found).standardizedFileURL
    }

    /// `a.swift:12`, `a.swift:12:5` y `a.swift:12-20` sin el final; `nil` si no llevan línea.
    private static func withoutLine(_ path: String) -> String? {
        guard let suffix = path.range(of: #":\d+([:-]\d+)*$"#, options: .regularExpression),
              suffix.lowerBound > path.startIndex else { return nil }
        return String(path[..<suffix.lowerBound])
    }
}
