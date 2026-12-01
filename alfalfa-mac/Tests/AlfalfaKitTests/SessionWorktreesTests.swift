@testable import AlfalfaKit
import XCTest

final class SessionWorktreesTests: XCTestCase {
    private let listing = #"{"version":2,"tipo":"worktrees_sesiones","total":2048,"worktrees":["#
        + #"{"ruta":"/Users/x/.alfalfa-worktrees/c1/e1","rama":"alfalfa/cola-c1-e1","bytes":2000,"existe":true,"#
        + #""de_alfalfa":true,"repositorio":"/repo","encargo":"Primero","sin_sesion":false,"#
        + #""limpieza":{"estado":"conservado","motivo":"tiene 1 commit sin integrar en main"},"#
        + #""cola":{"sesion":"cola","id":"c1"},"sesiones":["#
        + #"{"id":"hijo","papel":"trabaja","existe":true,"titulo":"Primero","en_uso":true},"#
        + #"{"id":"cola","papel":"cola","existe":true,"titulo":""},"#
        + #"{"id":"borrada","papel":"encargo","existe":false}]},"#
        + #"{"ruta":"/tmp/perdido","bytes":0,"existe":false,"de_alfalfa":false,"sin_sesion":true,"sesiones":[]}]}"#

    func testDecodesTheWorktrees() throws {
        guard case let .sessionWorktrees(list)? = AlfalfaMessage.decode(line: listing) else {
            return XCTFail("worktrees")
        }
        XCTAssertEqual(list.totalBytes, 2048)
        XCTAssertEqual(list.worktrees.map(\.name), ["e1", "perdido"])
        let first = list.worktrees[0]
        XCTAssertEqual(first.branch, "alfalfa/cola-c1-e1")
        XCTAssertEqual(first.bytes, 2000)
        XCTAssertTrue(first.byAlfalfa && first.exists && !first.orphan)
        XCTAssertEqual(first.job, "Primero")
        XCTAssertEqual(first.repository, "/repo")
        XCTAssertEqual(first.cleanupState, "conservado")
        XCTAssertEqual(first.sessions.map(\.role), [.works, .queue, .job])
        XCTAssertTrue(first.sessions[0].inUse)
        XCTAssertEqual(first.sessions[1].displayTitle, "Sesión cola")
        XCTAssertFalse(first.sessions[2].exists)
        XCTAssertTrue(list.worktrees[1].orphan)
        XCTAssertFalse(list.worktrees[1].exists)
    }

    func testWithoutWorktreesItIsNotAListing() {
        XCTAssertNil(AlfalfaMessage.decode(line: #"{"version":2,"tipo":"worktrees_sesiones","total":0}"#))
    }

    func testDecodesTheRemoval() {
        let line = #"{"version":2,"tipo":"worktree_quitado","ruta":"/w/e1","estado":"rama_conservada","#
            + #""motivo":"se quitó el worktree, pero Git conserva la rama","rama":"alfalfa/cola-c1-e1"}"#
        guard case let .worktreeRemoved(removal)? = AlfalfaMessage.decode(line: line) else {
            return XCTFail("quitado")
        }
        XCTAssertEqual(removal.state, .branchKept)
        XCTAssertEqual(removal.branch, "alfalfa/cola-c1-e1")
        XCTAssertTrue(removal.summary.hasPrefix("Worktree «e1» quitado"))
        let kept = WorktreeRemoval(path: "/w/e2", state: .kept, reason: "tiene 1 cambio sin confirmar")
        XCTAssertEqual(kept.summary, "«e2» se conserva: tiene 1 cambio sin confirmar")
        XCTAssertNil(AlfalfaMessage.decode(line: #"{"version":2,"tipo":"worktree_quitado","ruta":"/w","estado":"x"}"#))
    }
}
