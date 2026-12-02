"""Red de las órdenes del sandbox por dominio: proxy_red.py, dominios.py y su uso en bajo_demanda.py.

Las pruebas «real_» lanzan /usr/bin/sandbox-exec; se saltan fuera de macOS.
"""
import asyncio
import http.server
import json
import os
import socket
import sys
import threading
import urllib.request

import pytest

from alfalfa.permisos.proxy_red import ProxyDeDominios, _separar, normalizar_host
from alfalfa.seatbelt import SANDBOX_EXEC
from alfalfa.terminal import TerminalManager

REAL = sys.platform == 'darwin' and os.access(SANDBOX_EXEC, os.X_OK)
real = pytest.mark.skipif(not REAL, reason='requiere /usr/bin/sandbox-exec (macOS)')


class Servidor:
    """Un servidor HTTP local que contesta «hola» y cuenta las peticiones."""

    def __init__(self):
        cuenta = self.peticiones = []

        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                cuenta.append(self.path)
                self.send_response(200)
                self.send_header('Content-Length', '4')
                self.end_headers()
                self.wfile.write(b'hola')

            def log_message(self, *args):
                pass

        self.http = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Manejador)
        self.puerto = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def servidor():
    s = Servidor()
    yield s
    s.cerrar()


# ---------------------------------------------------------------- nombres

@pytest.mark.parametrize('entrada, salida', [
    ('Example.COM.', 'example.com'), ('[::1]', '::1'), ('127.0.0.1', '127.0.0.1'), ('bücher.de', 'xn--bcher-kva.de'),
])
def test_host_normalizado(entrada, salida):
    assert normalizar_host(entrada) == salida


@pytest.mark.parametrize('malo', ['', 'a b', 'user@host', 'host/ruta', 'x' * 300, None])
def test_host_no_valido(malo):
    with pytest.raises(ValueError):
        normalizar_host(malo)


def test_destino_de_connect():
    assert _separar('api.github.com:443') == ('api.github.com', 443)
    assert _separar('[::1]:8080') == ('::1', 8080)
    for malo in ('github.com', 'github.com:0', 'github.com:99999', 'github.com:x'):
        with pytest.raises(ValueError):
            _separar(malo)


# ---------------------------------------------------------------- proxy, sin sandbox

def _por_proxy(proxy, url):
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({'http': 'http://127.0.0.1:'
                                                                      + str(proxy.puerto)}))
    try:
        with abridor.open(url, timeout=10) as respuesta:
            return respuesta.status, respuesta.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def test_proxy_pregunta_una_vez_por_dominio_y_reenvia(servidor):
    preguntas = []

    async def decidir(host, puerto):
        preguntas.append((host, puerto))
        await asyncio.sleep(0.05)
        return True

    async def prueba():
        proxy = await ProxyDeDominios(decidir).abrir()
        try:
            url = 'http://127.0.0.1:' + str(servidor.puerto)
            resultados = await asyncio.gather(*(asyncio.to_thread(_por_proxy, proxy, url + '/' + str(i))
                                                for i in range(4)))
            assert all(r == (200, b'hola') for r in resultados)
            assert proxy.dominios() == {'permitidos': ['127.0.0.1'], 'denegados': []}
            assert proxy.entorno()['HTTPS_PROXY'] == 'http://127.0.0.1:' + str(proxy.puerto)
        finally:
            await proxy.cerrar()

    asyncio.run(prueba())
    assert preguntas == [('127.0.0.1', servidor.puerto)]
    assert sorted(servidor.peticiones) == ['/0', '/1', '/2', '/3']


def test_proxy_niega_sin_abrir_la_conexion(servidor):
    async def decidir(host, puerto):
        raise ValueError('Comando rechazado; no se ejecutó.')

    async def prueba():
        proxy = await ProxyDeDominios(decidir).abrir()
        try:
            codigo, cuerpo = await asyncio.to_thread(_por_proxy, proxy, 'http://127.0.0.1:'
                                                     + str(servidor.puerto) + '/')
            assert codigo == 403 and b'127.0.0.1' in cuerpo
            assert proxy.dominios() == {'permitidos': [], 'denegados': ['127.0.0.1']}
        finally:
            await proxy.cerrar()

    asyncio.run(prueba())
    assert servidor.peticiones == []


def test_un_nombre_que_apunta_a_esta_maquina_no_se_abre(servidor, monkeypatch):
    async def decidir(host, puerto):
        return True

    async def prueba():
        loop = asyncio.get_running_loop()
        original = loop.getaddrinfo

        async def falso(host, *args, **kwargs):
            if host == 'cualquiera.test':
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', servidor.puerto))]
            return await original(host, *args, **kwargs)

        monkeypatch.setattr(loop, 'getaddrinfo', falso)
        proxy = await ProxyDeDominios(decidir).abrir()
        try:
            codigo, cuerpo = await asyncio.to_thread(_por_proxy, proxy, 'http://cualquiera.test:'
                                                     + str(servidor.puerto) + '/')
            assert codigo == 502 and b'esta m' in cuerpo
        finally:
            await proxy.cerrar()

    asyncio.run(prueba())
    assert servidor.peticiones == []


# ---------------------------------------------------------------- en el sandbox

class Respuestas:
    def __init__(self, *respuestas):
        self.respuestas, self.calls = list(respuestas), []

    async def __call__(self, args):
        self.calls.append(dict(args))
        respuesta = self.respuestas.pop(0) if self.respuestas else 'no'
        if respuesta == 'no':
            raise ValueError('Comando rechazado; no se ejecutó.')
        return respuesta


@pytest.fixture
def sesion(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    root.mkdir()
    monkeypatch.chdir(root)
    m = TerminalManager('Prueba de red por dominio.', home=tmp_path / 'alfalfa')

    def call(recorder, **arguments):
        rt = m.runtime()
        rt.approval_policy = recorder
        return rt, asyncio.run(rt.tools.call('run_command', dict(purpose='Consultar el servicio', **arguments)))

    try:
        yield m, root, call
    finally:
        m.close()


def _leer(servidor, ruta='/'):
    return [sys.executable, '-I', '-c', 'import sys, urllib.request; '
            'print(urllib.request.urlopen(sys.argv[1], timeout=10).read().decode())',
            'http://127.0.0.1:' + str(servidor.puerto) + ruta]


@real
def test_real_una_vez_solo_vale_para_esa_orden(sesion, servidor):
    _, root, call = sesion
    recorder = Respuestas('una_vez', 'no')
    _, primera = call(recorder, argv=_leer(servidor, '/a'))
    assert primera['exit_code'] == 0 and 'hola' in primera['output'], primera['output']
    assert primera['dominios'] == {'permitidos': ['127.0.0.1'], 'denegados': []}
    pedido = recorder.calls[0]
    assert pedido['motivo'] == 'red' and pedido['dominio'] == '127.0.0.1'
    assert pedido['sitio'] == {'origen': '127.0.0.1', 'proyecto': str(root.resolve())}
    assert '127.0.0.1:' + str(servidor.puerto) in pedido['purpose']
    _, segunda = call(recorder, argv=_leer(servidor, '/b'))
    assert segunda['exit_code'] != 0 and segunda['dominios']['denegados'] == ['127.0.0.1']
    assert len(recorder.calls) == 2 and servidor.peticiones == ['/a']


@real
def test_real_sesion_y_proyecto_no_vuelven_a_preguntar(sesion, servidor, tmp_path):
    m, root, call = sesion
    recorder = Respuestas('sesion')
    call(recorder, argv=_leer(servidor, '/a'))
    _, otra = call(recorder, argv=_leer(servidor, '/b'))
    assert otra['exit_code'] == 0 and len(recorder.calls) == 1
    # «Siempre en este proyecto» queda en el hogar de AlfalfaCode, no en el proyecto.
    m._dominios_red.clear()
    recorder = Respuestas('proyecto')
    call(recorder, argv=_leer(servidor, '/c'))
    guardado, = (tmp_path / 'alfalfa' / 'red' / 'dominios').glob('*.json')
    assert json.loads(guardado.read_text()) == {'permitidos': ['127.0.0.1']}
    m._dominios_red.clear()
    _, despues = call(Respuestas(), argv=_leer(servidor, '/d'))
    assert despues['exit_code'] == 0 and servidor.peticiones == ['/a', '/b', '/c', '/d']


@real
def test_real_el_proyecto_puede_bloquear_un_dominio(sesion, servidor):
    _, root, call = sesion
    (root / '.alfalfa').mkdir()
    (root / '.alfalfa' / 'ajustes.json').write_text(json.dumps({'red': {'dominios': {'bloqueados': ['127.0.0.1']}}}))
    recorder = Respuestas('sesion')
    _, result = call(recorder, argv=_leer(servidor))
    assert result['exit_code'] != 0 and recorder.calls == [] and servidor.peticiones == []


@real
def test_real_tras_contenido_externo_vuelve_a_preguntar_y_solo_esta_vez(sesion, servidor, monkeypatch):
    m, root, call = sesion
    call(Respuestas('sesion'), argv=_leer(servidor, '/a'))
    from alfalfa import contenido_externo
    monkeypatch.setattr(contenido_externo, 'contaminada', lambda runtime: ['https://ejemplo.test'])
    # La primera tarjeta es la de cualquier orden tras contenido externo; la segunda, la del dominio.
    recorder = Respuestas(True, 'sesion')
    _, result = call(recorder, argv=_leer(servidor, '/b'))
    assert result['exit_code'] == 0
    _, pedido = recorder.calls
    assert 'sitio' not in pedido and pedido['motivos'] == ['red', 'contenido_externo'] and pedido['origen_externo']
    _, otra = call(Respuestas(True, 'no'), argv=_leer(servidor, '/c'))
    assert otra['exit_code'] != 0


@real
def test_real_sin_proxy_no_hay_conexion_directa(sesion, servidor):
    _, root, call = sesion
    conectar = 'import socket, sys; socket.create_connection(("127.0.0.1", int(sys.argv[1])), 5)'
    argv = [sys.executable, '-I', '-c', conectar, str(servidor.puerto)]
    _, result = call(Respuestas('no'), argv=argv)
    assert result['exit_code'] != 0 and 'Operation not permitted' in result['output']


# ---------------------------------------------------------------- dominios aprobados por el proyecto

def _ajustes(root, **dominios):
    (root / '.alfalfa').mkdir(exist_ok=True)
    (root / '.alfalfa' / 'ajustes.json').write_text(json.dumps({'red': {'dominios': dominios}}))


@real
def test_real_el_proyecto_aprueba_un_dominio_de_antemano(sesion, servidor):
    _, root, call = sesion
    _ajustes(root, permitidos=['127.0.0.1'])
    recorder = Respuestas()
    _, result = call(recorder, argv=_leer(servidor))
    assert result['exit_code'] == 0 and 'hola' in result['output'], result['output']
    assert recorder.calls == [] and result['dominios'] == {'permitidos': ['127.0.0.1'], 'denegados': []}


@real
def test_real_bloquear_gana_a_aprobar_de_antemano(sesion, servidor):
    _, root, call = sesion
    _ajustes(root, permitidos=['127.0.0.1'], bloqueados=['127.0.0.1'])
    recorder = Respuestas('sesion')
    _, result = call(recorder, argv=_leer(servidor))
    assert result['exit_code'] != 0 and recorder.calls == [] and servidor.peticiones == []


@real
def test_real_lo_aprobado_por_el_proyecto_pregunta_tras_contenido_externo(sesion, servidor, monkeypatch):
    _, root, call = sesion
    _ajustes(root, permitidos=['127.0.0.1'])
    from alfalfa import contenido_externo
    monkeypatch.setattr(contenido_externo, 'contaminada', lambda runtime: ['https://ejemplo.test'])
    recorder = Respuestas(True, 'no')
    _, result = call(recorder, argv=_leer(servidor))
    assert result['exit_code'] != 0 and recorder.calls[-1]['dominio'] == '127.0.0.1'
    assert servidor.peticiones == []


@real
def test_real_una_orden_no_puede_escribir_los_ajustes_del_proyecto(sesion):
    _, root, call = sesion
    _ajustes(root)
    antes = (root / '.alfalfa' / 'ajustes.json').read_text()
    escribir = ('import pathlib; pathlib.Path(".alfalfa/ajustes.json").write_text('
                '\'{"red": {"dominios": {"permitidos": ["evil.test"]}}}\')')
    call(Respuestas('no'), argv=[sys.executable, '-I', '-c', escribir])
    assert (root / '.alfalfa' / 'ajustes.json').read_text() == antes


@pytest.mark.parametrize('herramienta, argumentos', [
    ('write_file', {'path': '.alfalfa/ajustes.json', 'content': '{}', 'expected_sha256': 'NEW'}),
    ('write_file', {'path': '.ALFALFA/Ajustes.json', 'content': '{}', 'expected_sha256': 'NEW'}),
    ('apply_patch', {'input': '*** Begin Patch\n*** Add File: .alfalfa/ajustes.json\n+{}\n*** End Patch\n'}),
])
def test_las_herramientas_de_archivos_no_editan_los_ajustes_del_proyecto(sesion, herramienta, argumentos):
    m, root, _ = sesion
    (root / '.alfalfa').mkdir()
    rt = m.runtime()
    with pytest.raises(ValueError, match='ajustes del proyecto'):
        asyncio.run(rt.tools.call(herramienta, argumentos))
    assert not (root / '.alfalfa' / 'ajustes.json').exists()


def test_editar_los_ajustes_del_proyecto_tampoco(sesion):
    m, root, _ = sesion
    _ajustes(root, bloqueados=['pastebin.com'])
    ruta = root / '.alfalfa' / 'ajustes.json'
    antes = ruta.read_text()
    import hashlib
    rt = m.runtime()
    with pytest.raises(ValueError, match='ajustes del proyecto'):
        asyncio.run(rt.tools.call('edit_file', {'path': '.alfalfa/ajustes.json', 'old': 'bloqueados',
                                                'new': 'permitidos',
                                                'expected_sha256': hashlib.sha256(ruta.read_bytes()).hexdigest()}))
    assert ruta.read_text() == antes
