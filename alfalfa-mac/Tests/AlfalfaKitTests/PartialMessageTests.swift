@testable import AlfalfaKit
import XCTest

/// La respuesta del agente a trozos (PACAI con el perfil `ui` y un proveedor que trocea): el cliente la pasa según
/// llega y la conversación la pinta en su sitio, sin repetirla al final; si el motor la descarta, se quita.
final class PartialMessageTests: XCTestCase {

    // MARK: - Cliente PACAI

    func testEachDeltaGoesOutWithTheTextSoFarAndItsScreens() throws {
        let client = Self.clientWithMessage()
        let first = client.receive(Self.delta([["type": "text", "text": "Tus "]]))
        let second = client.receive(Self.delta([["type": "text", "text": "tickets:"], Self.block(rev: 1)]))
        guard case let .partialMessage(one)? = first.events.first,
              case let .partialMessage(two)? = second.events.first else {
            return XCTFail("sin trozos: \(first.events) \(second.events)")
        }
        XCTAssertEqual(one, PartialMessage(id: Self.message, text: "Tus "))
        XCTAssertEqual(two.text, "Tus tickets:")
        XCTAssertEqual(two.screens.map(\.rev), [1], "sólo las pantallas de este trozo")
        let end = client.receive(Self.envelope("message_end", ["message_id": Self.message,
                                                               "blocks": [Self.block(rev: 2, replace: true)]]))
        guard case let .event(event)? = end.events.first else { return XCTFail("sin evento: \(end.events)") }
        XCTAssertEqual(event.text, "Tus tickets:")
        XCTAssertEqual(event.messageID, Self.message)
        XCTAssertEqual(event.screens.map(\.rev), [1, 2])
    }

    func testAMessageThatNeverWentOutInPiecesHasNoMessageID() throws {
        let client = Self.clientWithMessage()
        let end = client.receive(Self.envelope("message_end", ["message_id": Self.message,
                                                               "blocks": [["type": "text", "text": "Hecho"]]]))
        guard case let .event(event)? = end.events.first else { return XCTFail("sin evento: \(end.events)") }
        XCTAssertNil(event.messageID)
    }

    func testASubagentDoesNotGoOutInPieces() throws {
        let client = PacaiClient()
        _ = client.start()
        _ = client.receive(Self.envelope("run_started", ["input_id": "c_1"], id: Self.run))
        _ = client.receive(Self.envelope("run_started", ["parent_run_id": Self.run, "alfalfa": ["agent": "explorar"]],
                                         id: "m_run00000002"))
        _ = client.receive(Self.envelope("message_start", ["run_id": "m_run00000002", "role": "assistant"],
                                         id: Self.message))
        XCTAssertEqual(client.receive(Self.delta([["type": "text", "text": "Busco"]])).events, [])
    }

    func testTheDiscardNoticeNamesTheMessage() {
        let client = Self.clientWithMessage()
        let output = client.receive(Self.envelope("alfalfa.partial_discarded",
                                                  ["run_id": Self.run, "message_id": Self.message]))
        XCTAssertEqual(output.events, [.partialDiscarded(id: Self.message)])
    }

    // MARK: - Conversación

    func testThePiecesUpdateOneAnswerAndTheFinalOneDoesNotRepeatIt() {
        var timeline = Timeline()
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "Tus ")))
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "Tus tickets:",
                                                      screens: [Self.update(rev: 1)])))
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "Tus tickets:",
                                                      screens: [Self.update(rev: 2)])))
        XCTAssertEqual(Self.kinds(timeline), ["agent:Tus tickets:", "screen2"])
        timeline.apply(.event(AgentEvent(role: "agent", text: "Tus tickets:\n\nAvísame.", time: 7,
                                         screens: [Self.update(rev: 1), Self.update(rev: 2), Self.update(rev: 3)],
                                         messageID: Self.message)))
        XCTAssertEqual(Self.kinds(timeline), ["agent:Tus tickets:\n\nAvísame.", "screen3"])
        if case let .agent(id, _) = timeline.items[0] { XCTAssertEqual(timeline.agentTimes[id], 7) }
    }

    func testWithPlacementLatestTheScreenMovesDownOnlyOnceForTheWholeMessage() {
        var timeline = Timeline()
        timeline.apply(.event(AgentEvent(role: "agent", text: "Mira:", time: 1, screens: [Self.update(rev: 1)])))
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "Actualizo:",
                                                      screens: [Self.update(rev: 2, placement: .latest)])))
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "Actualizo:",
                                                      screens: [Self.update(rev: 3, placement: .latest)])))
        timeline.apply(.event(AgentEvent(role: "agent", text: "Actualizo:", time: 2,
                                         screens: [Self.update(rev: 4, placement: .latest)], messageID: Self.message)))
        XCTAssertEqual(Self.kinds(timeline), ["agent:Mira:", "screen1-old", "agent:Actualizo:", "screen4"])
    }

    func testADiscardedAnswerTakesAwayWhatItDrew() {
        var timeline = Timeline()
        timeline.apply(.event(AgentEvent(role: "agent", text: "Antes", time: 1)))
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "Encontré",
                                                      screens: [Self.update(rev: 1)])))
        // `cerrar_parcial`: el `message_end` con la foto de la pantalla nueva vacía y, después, el aviso.
        timeline.apply(.event(AgentEvent(role: "agent", text: "Encontré", time: 2, screens: [Self.update(rev: 2)],
                                         messageID: Self.message)))
        timeline.apply(.partialDiscarded(id: Self.message))
        XCTAssertEqual(Self.kinds(timeline), ["agent:Antes"])
        // La respuesta siguiente vuelve a pintar la pantalla desde cero.
        timeline.apply(.event(AgentEvent(role: "agent", text: "Encontré dos", time: 3, screens: [Self.update(rev: 3)])))
        XCTAssertEqual(Self.kinds(timeline), ["agent:Antes", "agent:Encontré dos", "screen3"])
    }

    func testAPieceWithOnlyAScreenDoesNotLeaveAnEmptyAnswer() {
        var timeline = Timeline()
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "", screens: [Self.update(rev: 1)])))
        XCTAssertEqual(Self.kinds(timeline), ["screen1"])
        timeline.apply(.partialMessage(PartialMessage(id: Self.message, text: "Listo.")))
        XCTAssertEqual(Self.kinds(timeline), ["screen1", "agent:Listo."])
    }

    // MARK: - Datos

    private static let run = "m_run00000001"
    private static let message = "m_msg00000001"

    private static func clientWithMessage() -> PacaiClient {
        let client = PacaiClient()
        _ = client.start()
        _ = client.receive(envelope("run_started", ["input_id": "c_1"], id: run))
        _ = client.receive(envelope("message_start", ["run_id": run, "role": "assistant"], id: message))
        return client
    }

    private static func delta(_ blocks: [[String: Any]]) -> String {
        envelope("message_delta", ["message_id": message, "blocks": blocks])
    }

    private static func block(rev: Int, replace: Bool = false) -> [String: Any] {
        ["type": "structured", "schema": "pacai.ui/1",
         "data": ["view": "tickets", "op": replace ? "replace" : "patch", "rev": rev, "alt": "Tickets",
                  "nodes": [["id": "root", "component": "Text", "props": ["text": "Hola"]]]]]
    }

    private static func update(rev: Int, placement: ScreenPlacement? = nil) -> ScreenUpdate {
        ScreenUpdate(view: "tickets", rev: rev, nodes: [ScreenNode(id: "root", component: "Text",
                                                                   props: ["text": .string("v\(rev)")])],
                     alt: "Tickets", placement: placement)
    }

    private static func kinds(_ timeline: Timeline) -> [String] {
        timeline.items.map { item in
            switch item {
            case let .agent(_, text): return "agent:" + text
            case let .screen(_, screen, live): return "screen\(screen.rev)" + (live ? "" : "-old")
            default: return "other"
            }
        }
    }

    private static func envelope(_ type: String, _ payload: [String: Any], id: String = "m_0000000000000009")
        -> String {
        let message: [String: Any] = ["pacai": "0.3", "id": id, "type": type, "sender": "agent", "seq": 1,
                                      "session": "s_" + String(repeating: "0", count: 32),
                                      "time": "2026-11-30T10:00:00.000Z", "payload": payload]
        return String(decoding: (try? JSONSerialization.data(withJSONObject: message)) ?? Data(), as: UTF8.self)
    }
}
