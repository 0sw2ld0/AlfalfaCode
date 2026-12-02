import AlfalfaKit
import SwiftUI

/// Una sesión que propone el agente, como la tarjeta «Nueva sesión» de Claude Code: «Nueva sesión»
/// la empieza aparte en la misma carpeta y «Hacerlo aquí» se lo pide a esta sesión.
struct SessionProposalCard: View {

    // MARK: - Propiedades

    let proposal: SessionProposal
    let canReply: Bool
    @ObservedObject var session: LiveSession
    @EnvironmentObject private var model: AppModel
    @State private var started = false
    @State private var expanded = false
    @State private var configuring = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: "plus.rectangle.on.rectangle").foregroundStyle(Theme.alfalfa)
                    .accessibilityHidden(true)
                Text(proposal.title).font(.system(size: 13.5, weight: .semibold)).lineLimit(2)
                Spacer(minLength: 0)
            }
            Text(proposal.task).font(.system(size: 12.5)).foregroundStyle(Theme.secondary)
                .lineLimit(expanded ? nil : 3).textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .onTapGesture { expanded.toggle() }
                .help(expanded ? "Pulsa para recoger el encargo" : "Pulsa para ver el encargo entero")
            if started || model.hasChild(for: proposal, of: session) {
                Label("Empezada en otra sesión", systemImage: "checkmark.circle.fill")
                    .font(.system(size: 12.5)).foregroundStyle(Theme.alfalfa)
            } else {
                buttons
            }
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.card, in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(Theme.cardBorder))
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Sesión propuesta: \(proposal.title)")
        .sheet(isPresented: $configuring) {
            ProposedSessionSheet(title: proposal.title, model: session.model, effort: session.effort) { modelName, effort in
                started = model.startProposed(proposal, from: session, model: modelName, effort: effort)
                return started
            }
        }
    }

    // MARK: - Propiedades privadas

    private var buttons: some View {
        HStack(spacing: 8) {
            Button { configuring = true } label: {
                Text("Nueva sesión…").font(.system(size: 13, weight: .medium)).foregroundStyle(Theme.dark)
                    .padding(.horizontal, 12).padding(.vertical, 7)
                    .background(Theme.light, in: RoundedRectangle(cornerRadius: 8))
            }
            .buttonStyle(.plain).disabled(model.launcher == nil)
            .help("Elige el modelo y el esfuerzo para empezar el encargo en una sesión aparte")
            Button { session.reply(SessionProposal.doItHere(proposal)) } label: {
                Text("Hacerlo aquí").font(.system(size: 13, weight: .medium)).foregroundStyle(Theme.text)
                    .padding(.horizontal, 12).padding(.vertical, 7)
                    .background(Theme.selection, in: RoundedRectangle(cornerRadius: 8))
            }
            .buttonStyle(.plain).disabled(!canReply).opacity(canReply ? 1 : 0.5)
            .help("Pide a esta sesión que lo haga ella")
        }
    }
}

private struct ProposedSessionSheet: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openSettings) private var openSettings
    @EnvironmentObject private var app: AppModel
    @State private var model: String
    @State private var effort: String

    let title: String
    let start: (String, String) -> Bool

    init(title: String, model: String, effort: String, start: @escaping (String, String) -> Bool) {
        self.title = title
        self.start = start
        _model = State(initialValue: model)
        _effort = State(initialValue: effort)
    }

    private var missingKey: Bool { app.info(for: model)?.missingKey != nil }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 5) {
                Text("Nueva sesión").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
                Text(title).foregroundStyle(Theme.secondary).lineLimit(2)
            }
            Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 8) {
                GridRow {
                    Text("Modelo").accessibilityHidden(true)
                    Menu {
                        ModelMenuItems(app: app, groups: app.modelGroups, selected: model) { model = $0 }
                    } label: {
                        Text(app.label(for: model)).lineLimit(1).truncationMode(.middle)
                    }
                    .accessibilityLabel("Modelo")
                }
                GridRow {
                    Text("Esfuerzo").accessibilityHidden(true)
                    Picker("Esfuerzo", selection: $effort) {
                        ForEach(Presentation.efforts, id: \.value) { option in
                            Text(option.label).tag(option.value)
                        }
                    }
                    .labelsHidden()
                }
            }
            if missingKey {
                Text("Configura el proveedor del modelo para empezar.")
                    .font(.callout).foregroundStyle(Theme.warning)
                HStack {
                    Button("Proveedores…") {
                        UserDefaults.standard.set(SettingsSection.proveedores.rawValue, forKey: Preferences.Key.section)
                        openSettings()
                    }
                    Button("Volver a comprobar") { Task { await app.reloadProviders() } }
                }
            }
            Divider()
            HStack {
                Spacer()
                Button("Cancelar", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Iniciar sesión") {
                    if start(model, effort) { dismiss() }
                }
                .keyboardShortcut(.defaultAction)
                .disabled(app.launcher == nil || missingKey)
            }
        }
        .padding(24)
        .frame(width: 440, alignment: .leading)
        .background(Theme.background)
        .foregroundStyle(Theme.text)
    }
}
