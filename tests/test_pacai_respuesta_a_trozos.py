"""La respuesta del modelo a trozos en PACAI (perfil ui): el texto y la primera valla de PACAI UI Lang salen mientras
llegan, en el mismo mensaje que cierra la respuesta final; lo que se descarta se deshace. También: el runtime junta el
NDJSON, el gestor quita los secretos y se guarda la cola, y el transporte de Alfalfa Cloud deja pasar los trozos."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from alfalfa.pacai import ui_lang
from alfalfa.pacai.sobre import Emisor
from alfalfa.pacai.traductor import Traductor
from alfalfa.pacai.ui import Catalogo
from tests.pacai_comun import SESION

PANTALLA = '''root Stack gap=medium > titulo,local_1,local_2
titulo Text "Encontré 2 restaurantes" style=title
local_1 Card "Brasa & Leña" subtitle="Carnes | Barranco" > reservar_1
reservar_1 Button "Reservar" variant=primary
local_2 Card "La Lisa Dorada" subtitle="Cebichería | Barranco" > reservar_2
reservar_2 Button "Reservar" variant=primary'''
FRASE = 'Encontré dos opciones en Barranco.\n\n'
RESPUESTA = FRASE + '```pacai-ui-lang view=locales\n' + PANTALLA + '\n```\n'


def traductor():
    t = Traductor(Emisor('agent', SESION), perfiles=('work', 'ui'), extensiones=('alfalfa',),
                  ui=Catalogo.de({'version': '1'}, {ui_lang.FLAG: '1'}))
    t.empezar_turno('c_00000001')
    return t


def a_trozos(t, texto, paso=9):
    mensajes = []
    for fin in range(paso, len(texto) + paso, paso):
        mensajes += t.parcial(texto[:fin])
    return mensajes


def textos(mensajes):
    return ''.join(b['text'] for m in mensajes if m['type'] == 'message_delta'
                   for b in m['payload']['blocks'] if b['type'] == 'text')


def pantallas(mensajes, op=None):
    return [b['data'] for m in mensajes if m['type'] in ('message_delta', 'message_end')
            for b in m['payload'].get('blocks', [])
            if b['type'] == 'structured' and (op is None or b['data']['op'] == op)]


def final(t, texto=RESPUESTA):
    return t.evento('evento', {'rol': 'agent', 'texto': texto})


def test_la_pantalla_sale_nodo_a_nodo_y_la_respuesta_final_cierra_el_mismo_mensaje():
    t = traductor()
    trozos = a_trozos(t, RESPUESTA)
    inicio, = [m for m in trozos if m['type'] == 'message_start']
    assert textos(trozos) == FRASE
    parches = pantallas(trozos, 'patch')
    assert len(parches) >= 6 and all(p['view'] == 'locales' for p in parches)
    revs = [p['rev'] for p in parches]
    assert revs == sorted(set(revs))                                   # siempre crecen
    assert {n['id'] for p in parches for n in p['nodes']} == {'root', 'titulo', 'local_1', 'reservar_1', 'local_2',
                                                              'reservar_2'}
    fin = final(t)
    assert not [m for m in fin if m['type'] == 'message_start']        # el mismo mensaje
    assert textos(fin) == ''                                           # el texto no se repite
    cierre, = [m for m in fin if m['type'] == 'message_end']
    assert cierre['payload']['message_id'] == inicio['id']
    foto, = pantallas([cierre], 'replace')
    assert foto['rev'] > max(revs) and len(foto['nodes']) == 6


def test_sin_pantalla_el_texto_sale_a_trozos_y_el_final_solo_trae_lo_que_faltaba():
    t = traductor()
    respuesta = 'Hola.\nTe ayudo a reservar en Barranco: dime para cuántas personas y qué día.'
    trozos = a_trozos(t, respuesta, paso=7)
    fin = final(t, respuesta)
    assert textos(trozos) + textos(fin) == respuesta
    assert len([m for m in trozos + fin if m['type'] == 'message_start']) == 1


def test_una_linea_que_empieza_por_comilla_invertida_espera_a_ver_si_es_la_valla():
    t = traductor()
    trozos = t.parcial(FRASE + '```pacai-ui-la')
    assert '`' not in textos(trozos) and textos(trozos) == FRASE


def test_descartar_deshace_la_pantalla_y_avisa():
    t = traductor()
    parches = pantallas(a_trozos(t, RESPUESTA[:len(FRASE) + 200]), 'patch')
    assert parches
    descarte = t.parcial(None)
    cierre, = [m for m in descarte if m['type'] == 'message_end']
    foto, = pantallas([cierre], 'replace')
    assert foto['view'] == 'locales' and foto['rev'] > max(p['rev'] for p in parches)
    assert [n['id'] for n in foto['nodes']] == ['root']                # la vista nueva queda vacía
    assert any(m['type'] == 'alfalfa.partial_discarded' for m in descarte)
    # La respuesta siguiente empieza su propio mensaje y su revisión sigue creciendo.
    siguiente = final(t)
    assert [m for m in siguiente if m['type'] == 'message_start']
    assert pantallas(siguiente, 'replace')[-1]['rev'] > foto['rev']


def test_cerrar_el_turno_descarta_lo_que_quedo_a_medias():
    t = traductor()
    a_trozos(t, RESPUESTA[:len(FRASE) + 120])
    cierre = t.cerrar_turno({'estado': 'completed'})
    assert any(m['type'] == 'alfalfa.partial_discarded' for m in cierre)


def test_una_valla_con_json_espera_a_la_respuesta_final():
    t = traductor()
    respuesta = FRASE + '```pacai-ui view=locales\n{"id":"root","component":"Stack","children":[]}\n```\n'
    assert pantallas(a_trozos(t, respuesta)) == []
    assert pantallas(final(t, respuesta), 'replace')


@pytest.mark.parametrize('marca,pegada', [('~~~', False), (':::', False), ('***', False),
                                           ('~~~', True), ('***', True), ('```', True)])
def test_una_valla_con_otra_marca_o_detras_de_una_frase_tambien_sale_a_trozos(marca, pegada):
    # Las vallas que `partir` acepta además de ``` al principio de la línea (otra marca, o detrás de una frase) se
    # pintan a trozos igual, y sus líneas nunca salen como texto: el final no repite lo que ya salió y el chat se
    # quedaría con la pantalla escrita.
    frase = FRASE.rstrip('\n') + ' ' if pegada else FRASE
    cierre = '```' if marca in ('***', '```') else marca
    respuesta = frase + f'{marca}pacai-ui-lang view=locales\n' + PANTALLA + f'\n{cierre}\nAvísame si reservo.'
    t = traductor()
    trozos = a_trozos(t, respuesta)
    assert textos(trozos) == frase
    parches = pantallas(trozos, 'patch')
    assert {n['id'] for p in parches for n in p['nodes']} == {'root', 'titulo', 'local_1', 'reservar_1', 'local_2',
                                                              'reservar_2'}
    fin = final(t, respuesta)
    assert 'pacai-ui' not in textos(trozos) + textos(fin) and 'root Stack' not in textos(trozos) + textos(fin)
    assert textos(fin).strip() == 'Avísame si reservo.'
    foto = pantallas(fin, 'replace')[-1]                                # la foto del cierre
    assert foto['view'] == 'locales' and len(foto['nodes']) == 6 and foto['rev'] > max(p['rev'] for p in parches)


def test_una_marca_suelta_en_el_texto_no_corta_lo_que_sale():
    t = traductor()
    respuesta = 'Esto es ***muy*** importante.\n\n***\n\nNada que dibujar: ~~~ y ::: también son texto.'
    trozos = a_trozos(t, respuesta, paso=5)
    assert textos(trozos) + textos(final(t, respuesta)) == respuesta


def test_pacai_ui_lang_sin_valla_no_se_pinta_a_trozos():
    t = traductor()
    assert a_trozos(t, PANTALLA + '\n') == []
    fin = final(t, PANTALLA)
    assert [m for m in fin if m['type'] == 'message_start'] and pantallas(fin, 'replace')


def test_sin_el_perfil_ui_no_hay_trozos():
    t = Traductor(Emisor('agent', SESION), perfiles=('work',), extensiones=('alfalfa',))
    t.empezar_turno('c_00000001')
    assert a_trozos(t, RESPUESTA) == []


# -- el runtime junta el NDJSON -----------------------------------------------------------------------------------

class RespuestaNdjson:
    status_code = 200

    def __init__(self, lineas):
        self.lineas = lineas

    async def aiter_lines(self):
        for linea in self.lineas:
            yield json.dumps(linea)


def test_el_runtime_junta_los_trozos_y_avisa_con_el_texto_que_lleva():
    from alfalfa.proveedores.nativo.runtime import NativeRuntime
    vistos = []
    lineas = [{'message': {'role': 'assistant', 'content': 'Hola '}, 'done': False},
              {'message': {'role': 'assistant', 'thinking': 'pienso'}, 'done': False},
              {'message': {'role': 'assistant', 'content': 'Lima.'}, 'done': False},
              {'message': {'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': 'x'}}]},
               'done': True, 'done_reason': 'stop', 'prompt_eval_count': 10, 'eval_count': 3,
               'alfalfa': {'cuotas': []}}]
    valor = asyncio.run(NativeRuntime._leer_trozos(None, RespuestaNdjson(lineas), vistos.append, 1))
    assert vistos == ['Hola ', 'Hola Lima.']
    assert valor['message'] == {'role': 'assistant', 'content': 'Hola Lima.', 'thinking': 'pienso',
                                'tool_calls': [{'function': {'name': 'x'}}]}
    assert valor['done'] is True and valor['eval_count'] == 3 and valor['alfalfa'] == {'cuotas': []}


def test_un_trozo_de_error_o_un_corte_sin_done_son_errores():
    from alfalfa.proveedores.nativo.runtime import NativeRuntime
    error = asyncio.run(NativeRuntime._leer_trozos(None, RespuestaNdjson([{'error': 'se cayó'}]), None, 1))
    assert error == {'error': 'se cayó'}
    corte = asyncio.run(NativeRuntime._leer_trozos(None, RespuestaNdjson(
        [{'message': {'content': 'Hola'}, 'done': False}]), None, 1))
    assert 'error' in corte


# -- el gestor quita los secretos y se guarda la cola ----------------------------------------------------------------

def test_el_gestor_quita_los_secretos_y_se_guarda_la_cola():
    from alfalfa.terminal import TerminalManager
    secreto = 'sk-' + 'x' * 60
    llegado = []
    transporte = SimpleNamespace(secretos=[secreto], pinta_parciales=lambda: True, parcial=llegado.append,
                                 clean=lambda texto: texto.replace(secreto, '[REDACTADO]'))
    gestor = SimpleNamespace(transport=transporte, mcp=None)
    al_texto = TerminalManager.respuesta_parcial(gestor, {})
    texto = 'La clave es ' + secreto + ' y nada más. ' + 'a' * 200
    for fin in range(1, len(texto) + 1, 5):
        al_texto(texto[:fin])
    assert llegado and all(secreto[:20] not in t for t in llegado)       # ni entero ni a medias
    assert '[REDACTADO]' in llegado[-1] and len(llegado[-1]) < len(texto)
    al_texto(None)
    assert llegado[-1] is None


def test_sin_un_transporte_que_pinte_no_hay_trozos():
    from alfalfa.terminal import TerminalManager
    assert TerminalManager.respuesta_parcial(SimpleNamespace(transport=None, mcp=None), {}) is None
    sin_pantallas = SimpleNamespace(pinta_parciales=lambda: False)
    assert TerminalManager.respuesta_parcial(SimpleNamespace(transport=sin_pantallas, mcp=None), {}) is None


# -- Alfalfa Cloud: los trozos pasan según llegan --------------------------------------------------------------------

def test_el_transporte_de_alfalfa_deja_pasar_los_trozos_y_recoge_la_cuota_del_ultimo():
    from alfalfa.proveedores.alfalfa import _TrozosConCuota
    lineas = [{'message': {'content': 'Ho'}, 'done': False}, {'message': {'content': 'la'}, 'done': False},
              {'message': {'content': ''}, 'done': True, 'prompt_eval_cached_count': 5,
               'alfalfa': {'cuotas': [{'proveedor': 'openai', 'usado_pct': 3.5, 'renueva': '2026-12-01'}]}}]
    cuerpo = ''.join(json.dumps(x) + '\n' for x in lineas).encode()
    respuesta = httpx.Response(200, headers={'content-type': 'application/x-ndjson'}, content=cuerpo)
    anotadas = []
    transporte = SimpleNamespace(_anotar_cuotas=anotadas.append)

    async def leer():
        return [trozo async for trozo in _TrozosConCuota(respuesta, transporte)]
    trozos = asyncio.run(leer())
    assert [json.loads(t)['message']['content'] for t in trozos] == ['Ho', 'la', '']
    assert json.loads(trozos[-1])['alfalfa_cache'] == 5
    assert anotadas[-1][0]['usado_pct'] == 3.5


def test_un_secreto_muy_largo_no_retiene_la_respuesta_entera():
    from alfalfa.terminal import RESERVA_PARCIAL, corte_seguro
    secreto = 'eyJ' + 'z' * 2100                      # un token de miles de caracteres, como los de algunos proveedores
    texto = 'Encontré tres opciones. ' * 20
    assert corte_seguro(texto, [secreto]) == len(texto) - RESERVA_PARCIAL     # no espera a que acabe la respuesta
    a_medias = texto + secreto[:900]
    corte = corte_seguro(a_medias, [secreto])
    assert corte == len(texto) and 'eyJ' not in a_medias[:corte]              # el principio del secreto no sale
