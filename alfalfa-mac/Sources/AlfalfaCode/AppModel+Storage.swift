import AlfalfaKit
import Foundation

/// Ajustes ▸ Almacenamiento: `alfalfa --espacio-sesiones`, `--liberar-sesiones` y `--worktrees-sesiones`.
extension AppModel {

    // MARK: - Propiedades

    /// Las sesiones abiertas en la app: nunca se ofrecen para liberar, aunque ahora no tengan
    /// el cerrojo (una dormida lo suelta entre turnos y su próximo mensaje fallaría).
    var openSessionIDs: Set<String> { Set(live.compactMap(\.sessionID)) }

    // MARK: - Métodos públicos

    func sessionStorage() async -> (storage: SessionStorage?, error: String?) {
        switch await storageQuery(["--espacio-sesiones"]) {
        case let .success(messages):
            for case let .sessionStorage(storage) in messages { return (storage, nil) }
            for case let .error(text) in messages { return (nil, text) }
            return (nil, "alfalfa no devolvió las sesiones guardadas.")
        case let .failure(error): return (nil, error.localizedDescription)
        }
    }

    /// Los worktrees de Git de las sesiones (`--worktrees-sesiones`): sólo se leen.
    func sessionWorktrees() async -> (worktrees: SessionWorktrees?, error: String?) {
        switch await storageQuery(["--worktrees-sesiones"]) {
        case let .success(messages):
            for case let .sessionWorktrees(worktrees) in messages { return (worktrees, nil) }
            for case let .error(text) in messages { return (nil, text) }
            return (nil, "alfalfa no devolvió los worktrees.")
        case let .failure(error): return (nil, error.localizedDescription)
        }
    }

    /// Quita un worktree de la lista (el usuario ya lo confirmó). El motor se niega si guarda trabajo.
    func removeWorktree(_ path: String) async -> (removal: WorktreeRemoval?, error: String?) {
        switch await storageQuery(["--quitar-worktree", path]) {
        case let .success(messages):
            for case let .worktreeRemoved(removal) in messages { return (removal, nil) }
            for case let .error(text) in messages { return (nil, text) }
            return (nil, "alfalfa no dijo si quitó el worktree.")
        case let .failure(error): return (nil, error.localizedDescription)
        }
    }

    /// Abre una sesión guardada por su id (desde Ajustes ▸ Almacenamiento). Devuelve false si ya no está.
    @discardableResult
    func resume(sessionID: String) -> Bool {
        guard let summary = summaries.first(where: { $0.id == sessionID }) else { return false }
        resume(summary)
        return true
    }

    /// Mueve `ids` a la Papelera (el usuario ya lo confirmó en la app). Las abiertas se quitan antes;
    /// las que estén en uso las salta el motor.
    func freeSessions(_ ids: Set<String>) async -> (freed: SessionsFreed?, error: String?) {
        let wanted = ids.subtracting(openSessionIDs).sorted()
        guard !wanted.isEmpty else { return (nil, "No hay ninguna sesión que se pueda mover.") }
        let result = await storageQuery(["--liberar-sesiones"] + wanted + ["--si"])
        await reload()
        switch result {
        case let .success(messages):
            for case let .sessionsFreed(freed) in messages { return (freed, nil) }
            for case let .error(text) in messages { return (nil, text) }
            return (nil, "alfalfa no dijo qué sesiones movió.")
        case let .failure(error): return (nil, error.localizedDescription)
        }
    }

    // MARK: - Métodos privados

    private func storageQuery(_ arguments: [String]) async -> Result<[AlfalfaMessage], Error> {
        guard let launcher else { return .failure(AlfalfaError.failed("No se encuentra la orden alfalfa.")) }
        do {
            return .success(try await AlfalfaProcess.query(launcher: launcher, arguments: arguments + ["--json"],
                                                           directory: home))
        } catch {
            return .failure(error)
        }
    }
}
