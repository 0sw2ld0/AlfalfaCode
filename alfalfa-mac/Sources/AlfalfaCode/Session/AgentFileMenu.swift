import AlfalfaKit
import AppKit
import SwiftUI
import UniformTypeIdentifiers

/// Abre los archivos que enlaza el agente y monta su menú de clic derecho. Qué se puede hacer con cada uno
/// lo decide `AgentFile`; aquí sólo se ponen las apps, los paneles y el portapapeles.
@MainActor
struct AgentFileActions {

    // MARK: - Constantes

    /// Marca las opciones de debajo del separador.
    private static let lower = 1

    // MARK: - Propiedades

    /// Carpeta de la sesión: ahí se buscan las rutas relativas.
    let folder: URL
    /// Un aviso en la conversación, cuando algo no se pudo hacer.
    let notice: (String) -> Void

    // MARK: - Métodos públicos

    /// El clic normal: abre el documento con su app. Lo que podría ejecutar algo sólo se enseña en el Finder.
    func open(_ url: URL) {
        let file = AgentFile(url)
        switch file.kind {
        case .missing: notice("No existe «\(file.url.path)».")
        case .folder: NSWorkspace.shared.open(file.target)
        case .blocked: reveal(file)
        case .document, .plainText:
            if let app = defaultApp(for: file) { open(file, with: app) } else { reveal(file) }
        }
    }

    /// El menú de un enlace, o `nil` si no lleva a un archivo.
    func menu(for link: URL) -> NSMenu? {
        guard case let .file(url) = AgentLinks.action(for: link, folder: folder) else { return nil }
        let file = AgentFile(url)
        let menu = NSMenu()
        menu.autoenablesItems = false
        // Sin esto, macOS añade al final un separador suelto para Servicios.
        menu.allowsContextMenuPlugIns = false
        if let reason = Self.reason(file.kind) {
            let item = NSMenuItem(title: reason, action: nil, keyEquivalent: "")
            item.isEnabled = false
            menu.addItem(item)
            menu.addItem(.separator())
        }
        let options = file.options
        let app = defaultApp(for: file)
        for option in options {
            if option == .saveAs || option == .copyPath, options.contains(.open), menu.items.last?.tag != Self.lower {
                menu.addItem(.separator())
            }
            guard let item = item(option, file: file, app: app) else { continue }
            if ![.open, .openInDefault, .openWith].contains(option) { item.tag = Self.lower }
            menu.addItem(item)
        }
        return menu
    }

    // MARK: - Métodos privados

    private static func reason(_ kind: AgentFile.Kind) -> String? {
        switch kind {
        case .missing: return "El archivo ya no existe"
        case .blocked: return "No se abre desde aquí: podría ejecutar algo"
        case .folder, .document, .plainText: return nil
        }
    }

    private func item(_ option: AgentFile.Option, file: AgentFile, app: URL?) -> NSMenuItem? {
        switch option {
        case .open:
            return ActionMenuItem(file.kind == .folder ? "Abrir carpeta" : "Abrir archivo") { open(file.url) }
        case .openInDefault:
            guard let app else { return nil }
            return appItem("Abrir en " + Self.name(app), app: app, file: file)
        case .openWith:
            let item = NSMenuItem(title: "Abrir con", action: nil, keyEquivalent: "")
            item.submenu = openWithMenu(file, excluding: app)
            return item
        case .saveAs: return ActionMenuItem("Guardar como…") { saveAs(file) }
        case .copyPath: return ActionMenuItem("Copiar ruta") { Self.copy(file.url.path) }
        case .copyContents: return ActionMenuItem("Copiar contenido del archivo") { copyContents(file) }
        case .reveal: return ActionMenuItem("Mostrar en el Finder") { reveal(file) }
        }
    }

    private func appItem(_ title: String, app: URL, file: AgentFile) -> NSMenuItem {
        let item = ActionMenuItem(title) { open(file, with: app) }
        let icon = NSWorkspace.shared.icon(forFile: app.path)
        icon.size = NSSize(width: 16, height: 16)
        item.image = icon
        return item
    }

    private func openWithMenu(_ file: AgentFile, excluding app: URL?) -> NSMenu {
        let menu = NSMenu()
        menu.autoenablesItems = false
        var names = Set([app.map(Self.name)].compactMap { $0 })
        let apps = NSWorkspace.shared.urlsForApplications(toOpen: Self.type(file)).filter(canOffer)
            .filter { names.insert(Self.name($0)).inserted }
            .sorted { Self.name($0).localizedStandardCompare(Self.name($1)) == .orderedAscending }
        for app in apps { menu.addItem(appItem(Self.name(app), app: app, file: file)) }
        if !apps.isEmpty { menu.addItem(.separator()) }
        menu.addItem(ActionMenuItem("Otra app…") { chooseApp(file) })
        return menu
    }

    private func chooseApp(_ file: AgentFile) {
        let panel = NSOpenPanel()
        panel.directoryURL = URL(fileURLWithPath: "/Applications", isDirectory: true)
        panel.allowedContentTypes = [.application]
        panel.message = "Elige con qué app abrir «\(file.url.lastPathComponent)»."
        panel.prompt = "Abrir"
        guard panel.runModal() == .OK, let app = panel.url else { return }
        guard canOffer(app) else {
            notice("No se abrió «\(file.url.lastPathComponent)» con \(Self.name(app)): podría ejecutarlo.")
            return
        }
        open(file, with: app)
    }

    /// Siempre con una app concreta: el agente puede marcar un archivo para que el sistema lo abra con otra.
    private func open(_ file: AgentFile, with app: URL) {
        // El archivo pudo cambiar mientras el menú estaba abierto.
        guard AgentFile(file.url) == file else {
            notice("«\(file.url.lastPathComponent)» ha cambiado. Vuelve a abrirlo.")
            return
        }
        NSWorkspace.shared.open([file.target], withApplicationAt: app, configuration: .init()) { _, error in
            guard let error else { return }
            let text = error.localizedDescription
            Task { @MainActor in notice("No se pudo abrir «\(file.url.lastPathComponent)»: \(text)") }
        }
    }

    private func reveal(_ file: AgentFile) {
        NSWorkspace.shared.activateFileViewerSelecting([file.url])
    }

    private func saveAs(_ file: AgentFile) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = file.url.lastPathComponent
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let destination = panel.url else { return }
        // Un vídeo grande tarda: fuera del hilo principal.
        Task {
            do {
                try await Task.detached { try file.save(to: destination) }.value
            } catch {
                notice("No se pudo guardar «\(destination.lastPathComponent)»: \(error.localizedDescription)")
            }
        }
    }

    private func copyContents(_ file: AgentFile) {
        if file.contents == .image {
            MediaClipboard.copy(MarkdownMedia(alt: "", source: file.url.path, url: file.target, kind: .image))
        } else if let text = file.text() {
            Self.copy(text)
        } else {
            notice("No se pudo copiar «\(file.url.lastPathComponent)»: no es texto UTF-8.")
        }
    }

    private static func copy(_ text: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }

    // MARK: - Métodos privados: apps

    private static func type(_ file: AgentFile) -> UTType {
        if case let .document(type) = file.kind { return type }
        return .plainText
    }

    private func defaultApp(for file: AgentFile) -> URL? {
        switch file.kind {
        case .document, .plainText: break
        case .missing, .folder, .blocked: return nil
        }
        // La del tipo, no la del archivo: un atributo del archivo puede pedir Terminal.
        let type = Self.type(file)
        if let app = NSWorkspace.shared.urlForApplication(toOpen: type), canOffer(app) { return app }
        if let app = NSWorkspace.shared.urlsForApplications(toOpen: type).first(where: canOffer) { return app }
        return file.contents == .text
            ? NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.apple.TextEdit") : nil
    }

    private func canOffer(_ app: URL) -> Bool {
        let bundle = Bundle(url: app)
        let types = bundle?.infoDictionary?["CFBundleDocumentTypes"] as? [[String: Any]] ?? []
        return AgentFile.canOffer(app: app, bundleID: bundle?.bundleIdentifier,
                                  roles: types.compactMap { $0["CFBundleTypeRole"] as? String }, folder: folder)
    }

    private static func name(_ app: URL) -> String {
        let name = FileManager.default.displayName(atPath: app.path)
        return name.hasSuffix(".app") ? String(name.dropLast(4)) : name
    }
}

/// Una opción de menú con su acción.
private final class ActionMenuItem: NSMenuItem {

    // MARK: - Propiedades privadas

    private let handler: () -> Void

    // MARK: - Inicializadores

    init(_ title: String, handler: @escaping () -> Void) {
        self.handler = handler
        super.init(title: title, action: #selector(run), keyEquivalent: "")
        target = self
    }

    @available(*, unavailable)
    required init(coder: NSCoder) { fatalError("init(coder:) no se usa") }

    // MARK: - Métodos privados

    @objc private func run() { handler() }
}

private struct AgentFileActionsKey: EnvironmentKey {
    static let defaultValue: AgentFileActions? = nil
}

extension EnvironmentValues {
    /// Para los enlaces a archivos del texto del agente, cuando la vista está dentro de una sesión.
    var agentFiles: AgentFileActions? {
        get { self[AgentFileActionsKey.self] }
        set { self[AgentFileActionsKey.self] = newValue }
    }
}
