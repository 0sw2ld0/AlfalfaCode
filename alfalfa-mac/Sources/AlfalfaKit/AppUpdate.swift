import CryptoKit
import Foundation

/// Lo que publica `publicar.sh` como `version.json` en cada release de GitHub.
public struct ReleaseInfo: Decodable, Equatable, Sendable {
    public let version: String
    public let url: URL
    public let sha256: String
    public let tamano: Int64?
    public let fecha: String?
    public let notas: [String]?

    public init(version: String, url: URL, sha256: String, tamano: Int64? = nil, fecha: String? = nil,
                notas: [String]? = nil) {
        self.version = version
        self.url = url
        self.sha256 = sha256
        self.tamano = tamano
        self.fecha = fecha
        self.notas = notas
    }
}

/// Las reglas del actualizador de AlfalfaCode.app, el mismo que el de CuyCleaner: sólo se instala
/// un DMG de las releases de yuntakit/AlfalfaCode, con la huella publicada, firmado por el equipo de
/// CuyCoders y notarizado por Apple. La parte con interfaz y procesos está en `AppUpdater`.
public enum AppUpdatePolicy {

    // MARK: - Constantes

    /// `releases/latest` es la última release publicada (no borradores ni versiones previas).
    /// Es el de la app para Apple Silicon.
    public static let feed = URL(string: "https://github.com/yuntakit/AlfalfaCode/releases/latest/download/version.json")!
    /// El de la app para Intel: va en la misma release, con su propio DMG (`ARQ=x86_64 ./publicar.sh`).
    public static let intelFeed = URL(string: "https://github.com/yuntakit/AlfalfaCode/releases/latest/download/version-intel.json")!
    /// El procesador para el que se compiló esta app: cada una se actualiza con el DMG de la suya.
    public static var architecture: String {
        #if arch(x86_64)
        return "x86_64"
        #else
        return "arm64"
        #endif
    }
    public static let releasesPage = URL(string: "https://github.com/yuntakit/AlfalfaCode/releases/latest")!
    /// Sólo se instala lo firmado con este equipo de desarrollador (CuyCoders).
    public static let teamID = "FZ8TW9AWLE"
    public static let bundleIdentifier = "com.cuycoders.alfalfacode"
    /// Como mucho una comprobación automática cada 20 horas.
    public static let interval: TimeInterval = 20 * 3600
    /// Para probar el circuito entero sin GitHub: un `version.json` local (file://).
    public static let feedOverrideKey = "ALFALFA_ACTUALIZACION_FEED"

    // MARK: - Métodos

    /// El feed de este arranque: el de GitHub para este procesador, o uno local (file://) si se
    /// pidió para una prueba.
    public static func feed(environment: [String: String], architecture: String = architecture) -> URL {
        if let value = environment[feedOverrideKey], let url = URL(string: value), url.isFileURL { return url }
        return architecture == "x86_64" ? intelFeed : feed
    }

    /// ¿Corre aquí la app descargada? `cpuTypes` es `Bundle.executableArchitectures` de su
    /// ejecutable. Así un DMG del otro procesador nunca sustituye a la app que funciona.
    public static func runsHere(cpuTypes: [Int], architecture: String = architecture) -> Bool {
        let tipo = architecture == "x86_64" ? NSBundleExecutableArchitectureX86_64 : NSBundleExecutableArchitectureARM64
        return cpuTypes.contains(tipo)
    }

    /// «0.10.0» es más nueva que «0.9.9»; lo que no son números cuenta como 0.
    public static func isNewer(_ candidate: String, than installed: String) -> Bool {
        let a = candidate.split(separator: ".").map { Int($0) ?? 0 }
        let b = installed.split(separator: ".").map { Int($0) ?? 0 }
        for i in 0..<max(a.count, b.count) {
            let x = i < a.count ? a[i] : 0, y = i < b.count ? b[i] : 0
            if x != y { return x > y }
        }
        return false
    }

    /// El DMG tiene que venir de una release de yuntakit/AlfalfaCode por https. Con un feed local
    /// (prueba), también vale un DMG local.
    public static func isTrustedDownload(_ url: URL, feed: URL = feed) -> Bool {
        guard url.pathExtension == "dmg" else { return false }
        if feed.isFileURL { return url.isFileURL }
        return url.scheme == "https" && url.host == "github.com"
            && url.path.hasPrefix("/yuntakit/AlfalfaCode/releases/download/")
    }

    /// Si toca avisar de `release`: más nueva, de un sitio de confianza y, si la busca la propia
    /// app (no el usuario), que no sea la versión que el usuario pidió omitir.
    public static func shouldOffer(_ release: ReleaseInfo, installed: String, skipped: String?, manual: Bool,
                                   feed: URL = feed) -> Bool {
        guard isNewer(release.version, than: installed), isTrustedDownload(release.url, feed: feed) else { return false }
        return manual || skipped != release.version
    }

    public static func isDue(lastCheck: Date?, now: Date = Date()) -> Bool {
        guard let lastCheck else { return true }
        return now.timeIntervalSince(lastCheck) >= interval
    }

    /// Huella SHA-256 en hexadecimal, leyendo el archivo por trozos.
    public static func sha256(of file: URL) throws -> String {
        let handle = try FileHandle(forReadingFrom: file)
        defer { try? handle.close() }
        var hasher = SHA256()
        while let chunk = try handle.read(upToCount: 1 << 20), !chunk.isEmpty { hasher.update(data: chunk) }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    /// Lo que escribe `codesign -dv`: ¿la firma es de nuestro equipo? Sólo la línea exacta.
    public static func signedByTeam(codesignDetails: String, team: String = teamID) -> Bool {
        codesignDetails.split(whereSeparator: \.isNewline).contains { $0 == "TeamIdentifier=\(team)" }
    }

    /// El cask del tap 0sw2ld0/tap. Declara `auto_updates true`: Homebrew deja que la app se
    /// actualice sola y `brew upgrade` no la toca. `--greedy` compara con la versión que instaló
    /// Homebrew, no con la del actualizador: si el tap va por detrás, la baja de versión.
    public static let homebrewCask = "alfalfacode"

    /// ¿La instaló Homebrew? Su Caskroom guarda el cask (`/opt/homebrew` en Apple Silicon,
    /// `/usr/local` en Intel o `HOMEBREW_PREFIX`). Sólo informa: el actualizador hace lo mismo.
    public static func installedByHomebrew(environment: [String: String] = ProcessInfo.processInfo.environment,
                                           exists: (String) -> Bool = { FileManager.default.fileExists(atPath: $0) })
        -> Bool {
        var prefixes = ["/opt/homebrew", "/usr/local"]
        if let custom = environment["HOMEBREW_PREFIX"], !custom.isEmpty { prefixes.insert(custom, at: 0) }
        return prefixes.contains { exists($0 + "/Caskroom/" + homebrewCask) }
    }

    /// Una app que macOS abrió desde una copia temporal («App Translocation») no puede cambiarse
    /// a sí misma: pasa si se abrió sin moverla con Finder a Aplicaciones.
    public static func isTranslocated(_ bundle: URL) -> Bool {
        bundle.path.contains("/AppTranslocation/")
    }
}
