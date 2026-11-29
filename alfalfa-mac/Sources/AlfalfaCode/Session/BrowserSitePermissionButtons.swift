import AlfalfaKit
import SwiftUI

struct BrowserSitePermissionButtons: View {
    let request: PermissionRequest
    @ObservedObject var session: LiveSession

    var body: some View {
        // El mismo permiso de tres alcances sirve para un dominio de las órdenes del sandbox (motivo `red`).
        let dominio = request.reason == .network
        VStack(alignment: .leading, spacing: 10) {
            Text(dominio
                 ? "Las órdenes podrán conectarse a ese dominio (cualquier puerto) y seguirán en el sandbox. "
                   + "Otros dominios vuelven a preguntar."
                 : "Este permiso sólo permite visitar ese origen (esquema, servidor y puerto). "
                   + "Formularios, contraseñas, descargas y red local conservan sus permisos.")
                .font(.system(size: 12)).foregroundStyle(Theme.muted)
            HStack(spacing: 10) {
                choice(dominio ? "Sólo esta orden" : "Una vez", "una_vez")
                choice(dominio ? "Este dominio · sesión" : "Este sitio · sesión", "sesion")
                choice("Siempre · este proyecto", "proyecto")
                Button("Rechazar") { session.answer(request.id, approved: false) }
            }
            .buttonStyle(.bordered)
            .disabled(session.answered.contains(request.id))
        }
    }

    private func choice(_ label: String, _ scope: String) -> some View {
        Button(label) { session.answerSitePermission(request.id, scope: scope) }
    }
}
