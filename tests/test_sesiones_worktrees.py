"""`--session-worktrees` y `buscar_sesiones` con `esta_sesion`.

- Los worktrees de una cola en paralelo salen con su rama, lo que ocupan y la sesión de la cola y la
  del encargo; también el de una sesión que trabaja dentro de un worktree, y uno que ya no nombra
  ninguna sesión. El repositorio principal no es un worktree.
- Tras compactar, el agente busca en lo anterior de su propia sesión, y el resumen se lo dice.
"""
import asyncio
import io
import json
import subprocess

import pytest

from alfalfa import terminal
from alfalfa.busqueda_sesiones import herramienta
from alfalfa.compactacion import RECORDAR, historial_compactado
from alfalfa.sesiones import worktrees
from tests.test_buscar_sesiones import Demo


def git(carpeta, *args):
    subprocess.run(['git', '-C', str(carpeta), '-c', 'user.name=Prueba', '-c', 'user.email=p@example.invalid',
                    *args], check=True, capture_output=True)


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.delenv('ALFALFA_BUSCAR_SESIONES', raising=False)
    d = Demo(tmp_path, monkeypatch)
    git(d.proyecto, 'init', '-q', '-b', 'main')
    (d.proyecto / 'app.py').write_text('print(1)\n')
    git(d.proyecto, 'add', '.')
    git(d.proyecto, 'commit', '-q', '-m', 'inicio')
    return d


def tarea(carpeta, **cambios):
    ruta = carpeta / 'task.json'
    datos = json.loads(ruta.read_text())
    datos.update(cambios)
    ruta.write_text(json.dumps(datos))


def test_lista_los_worktrees_con_su_rama_peso_y_sesiones(demo, tmp_path):
    propias = worktrees.carpeta_de_worktrees(demo.home) / 'c1'
    propias.mkdir(parents=True)
    de_cola = propias / 'e1'
    git(demo.proyecto, 'worktree', 'add', '-q', '-b', 'alfalfa/cola-c1-e1', str(de_cola))
    (de_cola / 'grande.bin').write_bytes(b'x' * 200_000)
    suelto = tmp_path / 'wt-a-mano'
    git(demo.proyecto, 'worktree', 'add', '-q', '-b', 'tema', str(suelto))
    (suelto / 'sub').mkdir()
    huerfano = propias / 'e2'
    git(demo.proyecto, 'worktree', 'add', '-q', '-b', 'alfalfa/cola-c1-e2', str(huerfano))

    cola = demo.crear('cola', [{'role': 'user', 'content': 'dos encargos'}], titulo='Cola de dos')
    tarea(cola, cola_encargos=dict(id='c1', modo='paralelo', encargos=[
        dict(id='e1', titulo='Primero', carpeta=str(de_cola), rama='alfalfa/cola-c1-e1', sesion='hijo',
             limpieza=dict(estado='conservado', motivo='tiene 1 commit sin integrar en main'))]))
    demo.crear('hijo', [{'role': 'user', 'content': 'primero'}], cwd=de_cola, titulo='Primero')
    demo.crear('amano', [{'role': 'user', 'content': 'hola'}], cwd=suelto / 'sub', titulo='En un worktree')
    demo.crear('normal', [{'role': 'user', 'content': 'hola'}], titulo='En el repositorio')

    filas = {f['ruta']: f for f in worktrees.listar(demo.home)}
    assert set(filas) == {str(de_cola.resolve()), str(suelto.resolve()), str(huerfano.resolve())}
    primero = filas[str(de_cola.resolve())]
    assert primero['rama'] == 'alfalfa/cola-c1-e1' and primero['existe'] and primero['de_alfalfa']
    assert primero['bytes'] >= 200_000 and primero['encargo'] == 'Primero'
    assert primero['repositorio'] == str(demo.proyecto.resolve())
    assert primero['cola'] == {'sesion': 'cola', 'id': 'c1'} and primero['limpieza']['estado'] == 'conservado'
    assert {(s['id'], s['papel'], s['titulo']) for s in primero['sesiones']} == {
        ('hijo', 'trabaja', 'Primero'), ('cola', 'cola', 'Cola de dos')}
    assert not primero['sin_sesion']
    a_mano = filas[str(suelto.resolve())]
    assert a_mano['rama'] == 'tema' and not a_mano['de_alfalfa']
    assert [(s['id'], s['papel']) for s in a_mano['sesiones']] == [('amano', 'trabaja')]
    assert filas[str(huerfano.resolve())]['sin_sesion'] and filas[str(huerfano.resolve())]['sesiones'] == []
    # Del que más ocupa al que menos.
    assert worktrees.listar(demo.home)[0]['ruta'] == str(de_cola.resolve())
    # El repositorio principal y una carpeta sin Git no son worktrees.
    assert worktrees.raiz_worktree(demo.proyecto) is None and worktrees.raiz_worktree(demo.otro) is None
    assert worktrees.raiz_worktree(suelto / 'sub') == suelto.resolve()


def test_una_carpeta_borrada_sale_como_que_ya_no_existe(demo):
    cola = demo.crear('cola', [{'role': 'user', 'content': 'x'}])
    perdida = worktrees.carpeta_de_worktrees(demo.home) / 'c9' / 'e1'
    tarea(cola, cola_encargos=dict(id='c9', encargos=[dict(id='e1', titulo='Uno', carpeta=str(perdida),
                                                           rama='alfalfa/cola-c9-e1', sesion='borrada')]))
    [fila] = worktrees.listar(demo.home)
    assert not fila['existe'] and fila['bytes'] == 0 and fila['rama'] == 'alfalfa/cola-c9-e1'
    assert {s['id']: s['existe'] for s in fila['sesiones']} == {'borrada': False, 'cola': True}
    assert not fila['sin_sesion']


def test_la_orden_en_json_y_en_texto(demo, tmp_path, monkeypatch):
    suelto = tmp_path / 'wt'
    git(demo.proyecto, 'worktree', 'add', '-q', '-b', 'tema', str(suelto))
    demo.crear('amano', [{'role': 'user', 'content': 'hola'}], cwd=suelto, titulo='Probar el worktree')
    salida = io.StringIO()
    monkeypatch.setattr('sys.stdout', salida)
    assert terminal.main(['--session-worktrees', '--json']) == 0
    [evento] = [json.loads(linea) for linea in salida.getvalue().splitlines()]
    assert evento['tipo'] == 'worktrees_sesiones' and evento['total'] == evento['worktrees'][0]['bytes']
    assert evento['worktrees'][0]['sesiones'][0]['id'] == 'amano'
    salida.seek(0)
    salida.truncate()
    assert terminal.main(['--worktrees-sesiones']) == 0
    texto = salida.getvalue()
    assert 'rama tema' in texto and 'sesión amano · Probar el worktree · trabaja aquí' in texto
    assert '1 worktree:' in texto


class _Gestor:
    transport = None
    mcp = None


def _runtime(demo, ident):
    gestor = _Gestor()
    gestor.home = demo.home

    class Runtime:
        manager = gestor
        task = {'id': ident, 'cwd': str(demo.proyecto)}
    return Runtime()


def test_esta_sesion_busca_solo_en_la_propia(demo):
    demo.crear('vieja', [{'role': 'user', 'content': 'la tarifa Luna era de 272K'}])
    demo.crear('actual', [{'role': 'user', 'content': 'apunta que la tarifa Luna es 272K'},
                          {'role': 'assistant', 'content': 'Apuntado: tarifa Luna a 272K.'}])
    rt = _runtime(demo, 'actual')
    otras = asyncio.run(herramienta.llamar(rt, {'consulta': 'tarifa Luna'}))
    assert {f['sesion'] for f in otras['resultados']} == {'vieja'}
    propia = asyncio.run(herramienta.llamar(rt, {'consulta': 'tarifa Luna', 'esta_sesion': True}))
    assert {f['sesion'] for f in propia['resultados']} == {'actual'} and len(propia['resultados']) == 2
    assert propia['alcance'] == 'sesion' and 'esta misma sesión' in propia['nota']
    # El texto «true» también vale, y lo de alrededor se lee con su ref.
    texto = asyncio.run(herramienta.llamar(rt, {'consulta': 'Apuntado', 'esta_sesion': 'true'}))
    contexto = asyncio.run(herramienta.llamar(rt, {'alrededor': texto['resultados'][0]['ref']}))
    assert [m['texto'] for m in contexto['mensajes']][-2:] == ['apunta que la tarifa Luna es 272K',
                                                               'Apuntado: tarifa Luna a 272K.']
    vacio = asyncio.run(herramienta.llamar(rt, {'consulta': 'inexistente', 'esta_sesion': True}))
    assert 'en lo anterior de esta sesión' in vacio['nota']
    assert 'esta_sesion' in herramienta.PROPIEDADES and 'compacted' in herramienta.DESCRIPCION


def test_el_resumen_dice_como_recordar_sólo_si_se_pide():
    sistema = {'role': 'system', 'content': 'S'}
    sin = historial_compactado(sistema, ['Hola'], 'R')
    con = historial_compactado(sistema, ['Hola'], 'R', recordar=True)
    assert RECORDAR not in sin[-1]['content']
    assert con[-1]['content'].endswith('R\n\n' + RECORDAR) and 'esta_sesion: true' in RECORDAR


def _cola_con_worktree(demo, ident='e1'):
    carpeta = worktrees.carpeta_de_worktrees(demo.home) / 'c1' / ident
    carpeta.parent.mkdir(parents=True, exist_ok=True)
    rama = 'alfalfa/cola-c1-' + ident
    git(demo.proyecto, 'worktree', 'add', '-q', '-b', rama, str(carpeta))
    cola = demo.crear('cola', [{'role': 'user', 'content': 'x'}], titulo='Cola')
    tarea(cola, cola_encargos=dict(id='c1', modo='paralelo', encargos=[
        dict(id=ident, titulo='Uno', carpeta=str(carpeta), rama=rama, sesion='hijo')]))
    demo.crear('hijo', [{'role': 'user', 'content': 'uno'}], cwd=carpeta, titulo='Uno')
    return carpeta, rama, cola


def _ramas(demo):
    salida = subprocess.run(['git', '-C', str(demo.proyecto), 'branch', '--format=%(refname:short)'],
                            capture_output=True, text=True, check=True).stdout
    return set(salida.split())


def test_quitar_uno_limpio_quita_carpeta_y_rama_de_la_cola_y_lo_apunta(demo):
    carpeta, rama, cola = _cola_con_worktree(demo)
    resultado = worktrees.quitar(demo.home, str(carpeta))
    assert resultado == {'ruta': str(carpeta.resolve()), 'estado': 'quitado', 'rama': rama}
    assert not carpeta.exists() and rama not in _ramas(demo)
    assert not carpeta.parent.exists()  # la carpeta vacía de la cola también
    encargo = json.loads((cola / 'task.json').read_text())['cola_encargos']['encargos'][0]
    assert encargo['limpieza']['estado'] == 'quitado'
    assert worktrees.listar(demo.home) == []  # ya no vuelve a salir


def test_se_conserva_con_cambios_commits_sueltos_o_una_sesion_abierta(demo, tmp_path):
    carpeta, rama, _ = _cola_con_worktree(demo)
    (carpeta / 'nuevo.txt').write_text('sin confirmar')
    resultado = worktrees.quitar(demo.home, str(carpeta))
    assert resultado['estado'] == 'conservado' and 'sin seguimiento' in resultado['motivo'] and carpeta.exists()
    (carpeta / 'nuevo.txt').unlink()
    # Un commit sin integrar: el worktree se quita, la rama se queda (git branch -d se niega).
    (carpeta / 'b.txt').write_text('b')
    git(carpeta, 'add', '.')
    git(carpeta, 'commit', '-q', '-m', 'b')
    resultado = worktrees.quitar(demo.home, str(carpeta))
    assert resultado['estado'] == 'rama_conservada' and not carpeta.exists() and rama in _ramas(demo)
    # HEAD suelto con un commit que no está en ninguna rama: se conserva.
    suelto = tmp_path / 'suelto'
    git(demo.proyecto, 'worktree', 'add', '-q', '--detach', str(suelto))
    (suelto / 'c.txt').write_text('c')
    git(suelto, 'add', '.')
    git(suelto, 'commit', '-q', '-m', 'c')
    demo.crear('suelta', [{'role': 'user', 'content': 'x'}], cwd=suelto)
    resultado = worktrees.quitar(demo.home, str(suelto))
    assert resultado['estado'] == 'conservado' and 'HEAD suelto' in resultado['motivo'] and suelto.exists()
    # Una sesión con el cerrojo tomado (trabajando o abierta en la app).
    import fcntl
    import os
    limpio = tmp_path / 'limpio'
    git(demo.proyecto, 'worktree', 'add', '-q', '-b', 'tema', str(limpio))
    abierta = demo.crear('abierta', [{'role': 'user', 'content': 'x'}], cwd=limpio, titulo='Abierta')
    fd = os.open(abierta / 'lock', os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        resultado = worktrees.quitar(demo.home, str(limpio))
        assert resultado['estado'] == 'conservado' and '«Abierta»' in resultado['motivo'] and limpio.exists()
    finally:
        os.close(fd)
    # Sin cerrojo sí: el worktree se va y su rama (no es de una cola) se queda.
    assert worktrees.quitar(demo.home, str(limpio))['estado'] == 'quitado'
    assert not limpio.exists() and 'tema' in _ramas(demo)


def test_solo_quita_worktrees_de_la_lista(demo, tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        worktrees.quitar(demo.home, str(demo.proyecto))
    ajeno = tmp_path / 'ajeno'
    git(demo.proyecto, 'worktree', 'add', '-q', '-b', 'ajena', str(ajeno))
    with pytest.raises(ValueError):
        worktrees.quitar(demo.home, str(ajeno))
    assert ajeno.exists()
    salida = io.StringIO()
    monkeypatch.setattr('sys.stdout', salida)
    assert terminal.main(['--remove-worktree', str(ajeno), '--json']) == 1
    assert json.loads(salida.getvalue())['tipo'] == 'error'
    carpeta, _, _ = _cola_con_worktree(demo)
    salida.seek(0)
    salida.truncate()
    assert terminal.main(['--quitar-worktree', str(carpeta), '--json']) == 0
    evento = json.loads(salida.getvalue())
    assert evento['tipo'] == 'worktree_quitado' and evento['estado'] == 'quitado'
