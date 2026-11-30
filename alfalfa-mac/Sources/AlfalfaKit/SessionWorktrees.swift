import Foundation

/// Un worktree de Git de las sesiones (`alfalfa --worktrees-sesiones --json`).
public struct SessionWorktree: Identifiable, Equatable, Sendable {

    // MARK: - Tipos

    /// Una sesión ligada al worktree.
    public struct Link: Identifiable, Equatable, Sendable {
        public enum Role: String, Sendable {
            /// Su carpeta de trabajo está dentro del worktree.
            case works = "trabaja"
            /// Es el encargo de la cola que lo creó.
            case job = "encargo"
            /// Lanzó la cola en paralelo que lo creó.
            case queue = "cola"
        }

        public let id: String
        public let title: String?
        public let role: Role
        /// La sesión sigue guardada (si no, sólo queda su nombre en la cola).
        public let exists: Bool
        public let inUse: Bool

        public var displayTitle: String { title ?? "Sesión \(id)" }

        public init(id: String, title: String? = nil, role: Role, exists: Bool = true, inUse: Bool = false) {
            self.id = id
            self.title = title
            self.role = role
            self.exists = exists
            self.inUse = inUse
        }

        init?(_ row: [String: Any]) {
            guard let id = row["id"] as? String, !id.isEmpty else { return nil }
            self.init(id: id, title: (row["titulo"] as? String).flatMap { $0.isEmpty ? nil : $0 },
                      role: Role(rawValue: row["papel"] as? String ?? "") ?? .works,
                      exists: row["existe"] as? Bool ?? false, inUse: row["en_uso"] as? Bool ?? false)
        }
    }

    // MARK: - Propiedades

    public let path: String
    public let branch: String?
    public let bytes: Int64
    /// La carpeta sigue en disco.
    public let exists: Bool
    /// Lo creó una cola en paralelo de AlfalfaCode (vive en `~/.alfalfa-worktrees`).
    public let byAlfalfa: Bool
    /// El repositorio principal del worktree.
    public let repository: String?
    /// El título del encargo de la cola, si lo creó una.
    public let job: String?
    public let sessions: [Link]
    /// Ninguna sesión guardada lo usa.
    public let orphan: Bool
    /// Lo que dijo la limpieza de la cola: `quitado`, `conservado`… y por qué.
    public let cleanupState: String?
    public let cleanupReason: String?

    public var id: String { path }
    public var name: String { (path as NSString).lastPathComponent }

    // MARK: - Inicialización

    public init(path: String, branch: String? = nil, bytes: Int64 = 0, exists: Bool = true, byAlfalfa: Bool = false,
                repository: String? = nil, job: String? = nil, sessions: [Link] = [], orphan: Bool = false,
                cleanupState: String? = nil, cleanupReason: String? = nil) {
        self.path = path
        self.branch = branch
        self.bytes = bytes
        self.exists = exists
        self.byAlfalfa = byAlfalfa
        self.repository = repository
        self.job = job
        self.sessions = sessions
        self.orphan = orphan
        self.cleanupState = cleanupState
        self.cleanupReason = cleanupReason
    }

    init?(_ row: [String: Any]) {
        guard let path = row["ruta"] as? String, !path.isEmpty else { return nil }
        let cleanup = row["limpieza"] as? [String: Any]
        self.init(path: path, branch: row["rama"] as? String, bytes: (row["bytes"] as? NSNumber)?.int64Value ?? 0,
                  exists: row["existe"] as? Bool ?? false, byAlfalfa: row["de_alfalfa"] as? Bool ?? false,
                  repository: row["repositorio"] as? String, job: row["encargo"] as? String,
                  sessions: (row["sesiones"] as? [[String: Any]] ?? []).compactMap(Link.init),
                  orphan: row["sin_sesion"] as? Bool ?? false, cleanupState: cleanup?["estado"] as? String,
                  cleanupReason: cleanup?["motivo"] as? String)
    }
}

/// `worktrees_sesiones`: los worktrees de las sesiones, del que más ocupa al que menos.
public struct SessionWorktrees: Equatable, Sendable {
    public var worktrees: [SessionWorktree]
    public var totalBytes: Int64

    public init(worktrees: [SessionWorktree], totalBytes: Int64 = 0) {
        self.worktrees = worktrees
        self.totalBytes = totalBytes
    }

    init?(_ object: [String: Any]) {
        guard let rows = object["worktrees"] as? [[String: Any]] else { return nil }
        self.init(worktrees: rows.compactMap(SessionWorktree.init),
                  totalBytes: (object["total"] as? NSNumber)?.int64Value ?? 0)
    }
}

/// `worktree_quitado`: respuesta a `--quitar-worktree RUTA --json`.
public struct WorktreeRemoval: Equatable, Sendable {
    public enum State: String, Sendable {
        case removed = "quitado"
        case kept = "conservado"
        /// Se quitó la carpeta, pero Git conserva la rama (tiene commits sin integrar).
        case branchKept = "rama_conservada"
    }

    public let path: String
    public let state: State
    public let reason: String?
    public let branch: String?

    /// Lo que se le dice al usuario en Ajustes.
    public var summary: String {
        let name = (path as NSString).lastPathComponent
        switch state {
        case .removed: return "Worktree «\(name)» quitado."
        case .branchKept: return "Worktree «\(name)» quitado; " + (reason ?? "Git conserva su rama.")
        case .kept: return "«\(name)» se conserva: " + (reason ?? "no se pudo quitar.")
        }
    }

    public init(path: String, state: State, reason: String? = nil, branch: String? = nil) {
        self.path = path
        self.state = state
        self.reason = reason
        self.branch = branch
    }

    init?(_ object: [String: Any]) {
        guard let path = object["ruta"] as? String,
              let state = State(rawValue: object["estado"] as? String ?? "") else { return nil }
        self.init(path: path, state: state, reason: object["motivo"] as? String, branch: object["rama"] as? String)
    }
}
