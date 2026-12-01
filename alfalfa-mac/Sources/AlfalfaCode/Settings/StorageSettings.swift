import AlfalfaKit
import SwiftUI

/// Ajustes ▸ Almacenamiento: lo que ocupa cada sesión guardada, para liberar disco.
///
/// Se eligen a mano o con «Sin usar hace más de N días» y van a la Papelera de macOS. Las que están
/// en uso o abiertas en la app no se pueden elegir (y el motor las salta igual). El motor también
/// las quita del índice de búsqueda y borra sus instantáneas de deshacer.
///
/// También enseña los worktrees de Git de las sesiones (los de las colas en paralelo y aquellos en
/// los que trabaja una sesión): lo que ocupa cada uno, su rama y a qué sesión está ligado. «Quitar…»
/// pide confirmación y el motor sólo lo quita si no guarda trabajo propio (nunca a la fuerza).
struct StorageSettings: View {

    // MARK: - Propiedades

    private static let bytes: ByteCountFormatter = {
        let format = ByteCountFormatter()
        format.countStyle = .file
        return format
    }()

    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            SettingsTitle(text: "Almacenamiento")
            if let error {
                Text(error).font(.system(size: 12)).foregroundStyle(Theme.danger)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let notice {
                Text(notice).font(.system(size: 12)).foregroundStyle(Theme.alfalfa)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let storage {
                totals(storage)
                worktreesBlock
                byAge(storage)
                list(storage)
            } else if error == nil {
                ProgressView().controlSize(.small)
            }
        }
        .task { await load() }
        .alert(confirmTitle, isPresented: $confirming) {
            Button("Mover a la Papelera", role: .destructive) { Task { await free() } }
            Button("Cancelar", role: .cancel) {}
        } message: {
            Text(storage?.notice ?? "")
        }
        .alert(removing.map { "¿Quitar el worktree «\($0.job ?? $0.name)»?" } ?? "",
               isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
               presenting: removing) { worktree in
            Button("Quitar", role: .destructive) { Task { await remove(worktree) } }
            Button("Cancelar", role: .cancel) {}
        } message: { worktree in
            Text(removeMessage(worktree))
        }
    }

    // MARK: - Propiedades privadas

    @State private var storage: SessionStorage?
    @State private var worktrees: SessionWorktrees?
    @State private var worktreesError: String?
    @State private var removing: SessionWorktree?
    @State private var selected: Set<String> = []
    @State private var order = SessionStorage.Order.size
    @State private var days = 30
    @State private var error: String?
    @State private var notice: String?
    @State private var busy = false
    @State private var confirming = false

    private var confirmTitle: String {
        let count = selected.count
        let what = count == 1 ? "la sesión elegida" : "las \(count) sesiones elegidas"
        return "¿Mover " + what + " a la Papelera (" + size(storage?.bytes(of: selected) ?? 0) + ")?"
    }

    private func totals(_ storage: SessionStorage) -> some View {
        SettingsBlock(title: "Sesiones guardadas",
                      detail: "Cada conversación guarda su historial, las fotos del espacio de trabajo y las imágenes "
                      + "que adjuntaste o generaste; las de imágenes son las que más ocupan.") {
            Text("\(storage.sessions.count) sesiones: \(size(storage.sessionsBytes)) · índice de búsqueda: "
                 + "\(size(storage.indexBytes)) · instantáneas de deshacer: \(size(storage.snapshotsBytes))")
                .font(.system(size: 12)).foregroundStyle(Theme.secondary)
        }
    }

    @ViewBuilder
    private var worktreesBlock: some View {
        SettingsBlock(title: "Worktrees de las sesiones",
                      detail: "Las copias de trabajo de Git que crean las colas en paralelo y aquellas en las que "
                      + "trabaja una sesión. «Quitar» sólo borra uno sin cambios sin confirmar ni commits fuera "
                      + "de una rama, y si ninguna de sus sesiones está abierta.") {
            if let worktreesError {
                Text(worktreesError).font(.system(size: 12)).foregroundStyle(Theme.danger)
                    .fixedSize(horizontal: false, vertical: true)
            } else if let worktrees {
                if worktrees.worktrees.isEmpty {
                    Text("Ninguna sesión tiene un worktree.").font(.system(size: 12)).foregroundStyle(Theme.secondary)
                } else {
                    VStack(alignment: .leading, spacing: 8) {
                        let count = worktrees.worktrees.count
                        Text((count == 1 ? "1 worktree: " : "\(count) worktrees: ") + size(worktrees.totalBytes))
                            .font(.system(size: 12)).foregroundStyle(Theme.secondary)
                        VStack(spacing: 0) {
                            ForEach(worktrees.worktrees) { worktree in
                                worktreeRow(worktree)
                                Divider().overlay(Theme.border)
                            }
                        }
                        .background(Theme.card, in: RoundedRectangle(cornerRadius: 8))
                    }
                }
            } else {
                ProgressView().controlSize(.small)
            }
        }
    }

    private func worktreeRow(_ worktree: SessionWorktree) -> some View {
        HStack(alignment: .top, spacing: 10) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(worktree.job ?? worktree.name).font(.system(size: 13, weight: .medium)).lineLimit(1)
                    if worktree.byAlfalfa { badge("Cola", Theme.muted) }
                    if !worktree.exists { badge("Ya no existe", Theme.danger) }
                    if worktree.orphan { badge("Sin sesión", Theme.warning) }
                }
                Text(Presentation.abbreviate(worktree.path))
                    .font(.system(size: 11, design: .monospaced)).foregroundStyle(Theme.muted)
                    .lineLimit(1).truncationMode(.middle)
                if let branch = worktree.branch {
                    Text("Rama " + branch).font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(Theme.secondary).lineLimit(1).truncationMode(.middle)
                }
                ForEach(worktree.sessions) { link in
                    HStack(spacing: 6) {
                        Text(roleText(link.role)).font(.system(size: 11)).foregroundStyle(Theme.muted)
                        if link.exists {
                            Button(link.displayTitle) {
                                if !model.resume(sessionID: link.id) {
                                    notice = "Esa sesión no está en la lista de sesiones guardadas."
                                }
                            }
                            .buttonStyle(.link).font(.system(size: 11)).lineLimit(1)
                            .help("Abrir la sesión " + link.id)
                        } else {
                            Text(link.displayTitle + " (ya no existe)").font(.system(size: 11))
                                .foregroundStyle(Theme.muted).lineLimit(1)
                        }
                        if link.inUse { badge("En uso", Theme.warning) }
                    }
                }
                if let reason = worktree.cleanupReason, worktree.cleanupState != nil {
                    Text("Se conserva: " + reason).font(.system(size: 11)).foregroundStyle(Theme.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 4) {
                Text(size(worktree.bytes)).font(.system(size: 12, design: .monospaced))
                if worktree.exists {
                    Button("Mostrar en Finder") {
                        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: worktree.path)])
                    }
                    .buttonStyle(.link).font(.system(size: 11))
                }
                Button("Quitar…", role: .destructive) { removing = worktree }
                    .buttonStyle(.link).font(.system(size: 11)).disabled(busy)
                    .help("Quitar este worktree si no guarda trabajo propio")
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 8)
        .opacity(worktree.exists ? 1 : 0.6)
    }

    private func removeMessage(_ worktree: SessionWorktree) -> String {
        var text = "Se borra la carpeta " + Presentation.abbreviate(worktree.path)
        if let branch = worktree.branch {
            text += branch.hasPrefix("alfalfa/cola-") ? " y su rama " + branch + " si ya está integrada."
                : ". La rama " + branch + " se queda."
        } else {
            text += "."
        }
        text += " Sólo se quita si no tiene cambios sin confirmar ni commits fuera de una rama."
        if worktree.sessions.contains(where: { $0.role == .works && $0.exists }) {
            text += " Las sesiones que trabajaban ahí se podrán leer, pero sin su carpeta."
        }
        return text
    }

    private func remove(_ worktree: SessionWorktree) async {
        busy = true
        defer { busy = false }
        let (removal, error) = await model.removeWorktree(worktree.path)
        notice = removal?.summary
        self.error = error
        let (worktrees, worktreesError) = await model.sessionWorktrees()
        self.worktrees = worktrees
        self.worktreesError = worktreesError
    }

    private func roleText(_ role: SessionWorktree.Link.Role) -> String {
        switch role {
        case .works: return "Trabaja aquí:"
        case .job: return "Encargo:"
        case .queue: return "Lanzó la cola:"
        }
    }

    private func byAge(_ storage: SessionStorage) -> some View {
        SettingsBlock(title: "Liberar por antigüedad",
                      detail: "Elige las que llevan tiempo sin usarse. Las fijadas, las abiertas y las que están "
                      + "trabajando no entran.") {
            HStack(spacing: 10) {
                Stepper("Sin usar hace más de \(days) días", value: $days, in: 1...365, step: days < 30 ? 1 : 15)
                Button("Elegirlas") {
                    selected = storage.unused(moreThan: days, open: model.openSessionIDs)
                    notice = selected.isEmpty ? "No hay sesiones sin usar hace más de \(days) días." : nil
                }
                .disabled(busy)
            }
        }
    }

    private func list(_ storage: SessionStorage) -> some View {
        let open = model.openSessionIDs
        return VStack(alignment: .leading, spacing: 8) {
            HStack {
                Picker("Ordenar", selection: $order) {
                    Text("Por tamaño").tag(SessionStorage.Order.size)
                    Text("Por último uso").tag(SessionStorage.Order.lastUse)
                }
                .pickerStyle(.segmented).frame(width: 260).labelsHidden()
                Spacer()
                let chosen = "\(selected.count) elegidas · " + size(storage.bytes(of: selected))
                Text(selected.isEmpty ? "Ninguna elegida" : chosen)
                    .font(.system(size: 12)).foregroundStyle(Theme.secondary)
                Button("Mover a la Papelera…", role: .destructive) { confirming = true }
                    .disabled(busy || selected.isEmpty)
            }
            VStack(spacing: 0) {
                ForEach(storage.sorted(by: order)) { session in
                    row(session, freeable: storage.freeable(session, open: open), open: open.contains(session.id))
                    Divider().overlay(Theme.border)
                }
            }
            .background(Theme.card, in: RoundedRectangle(cornerRadius: 8))
        }
    }

    private func row(_ session: StoredSessionUsage, freeable: Bool, open: Bool) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Toggle(isOn: Binding(get: { selected.contains(session.id) }, set: { on in
                if on { selected.insert(session.id) } else { selected.remove(session.id) }
            })) { EmptyView() }
                .toggleStyle(.checkbox).labelsHidden().disabled(!freeable || busy)
                .accessibilityLabel("Elegir " + session.displayTitle)
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(session.displayTitle).font(.system(size: 13, weight: .medium)).lineLimit(1)
                    if session.pinned { badge("Fijada", Theme.muted) }
                    if open { badge("Abierta", Theme.warning) } else if session.inUse { badge("En uso", Theme.warning) }
                }
                Text(session.cwd.map(Presentation.abbreviate) ?? "Sin carpeta")
                    .font(.system(size: 11, design: .monospaced)).foregroundStyle(Theme.muted)
                    .lineLimit(1).truncationMode(.middle)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 3) {
                Text(size(session.bytes)).font(.system(size: 12, design: .monospaced))
                Text(lastUse(session)).font(.system(size: 11)).foregroundStyle(Theme.muted)
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 8)
        .opacity(freeable ? 1 : 0.6)
    }

    private func badge(_ text: String, _ color: Color) -> some View {
        Text(text).font(.system(size: 10, weight: .semibold)).foregroundStyle(color)
            .padding(.horizontal, 5).padding(.vertical, 1)
            .overlay(RoundedRectangle(cornerRadius: 4).stroke(color.opacity(0.6)))
    }

    private func lastUse(_ session: StoredSessionUsage) -> String {
        switch session.daysUnused {
        case nil: return "—"
        case 0?: return "Hoy"
        case 1?: return "Ayer"
        case let days?: return "Hace \(days) días"
        }
    }

    private func size(_ value: Int64) -> String { Self.bytes.string(fromByteCount: value) }

    private func load() async {
        async let listing = model.sessionWorktrees()
        let (storage, error) = await model.sessionStorage()
        self.storage = storage
        self.error = error
        // Lo elegido que ya no está (o que ahora está abierto) se suelta.
        if let storage {
            let open = model.openSessionIDs
            let freeable = Set(storage.sessions.filter { storage.freeable($0, open: open) }.map(\.id))
            selected = selected.intersection(freeable)
        }
        let (worktrees, worktreesError) = await listing
        self.worktrees = worktrees
        self.worktreesError = worktreesError
    }

    private func free() async {
        busy = true
        defer { busy = false }
        let (freed, error) = await model.freeSessions(selected)
        selected = []
        notice = freed?.summary
        await load()
        if let error { self.error = error }
    }
}
