"""La carpeta temporal de la sesión: fuera del proyecto, abierta a las herramientas de archivos y con limpieza."""
import asyncio
import os
import subprocess
import time

import pytest

from alfalfa import temporales
from alfalfa.proveedores.nativo.herramientas import digest
from alfalfa.sesiones import espacio as sesiones_espacio
from alfalfa.terminal import TerminalManager, temporal_manual


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    raiz, tmp = tmp_path / 'proyecto', tmp_path / 'tmp'
    raiz.mkdir()
    tmp.mkdir()
    subprocess.run(['git', 'init', '-q', str(raiz)], check=True)
    monkeypatch.chdir(raiz)
    monkeypatch.setenv('TMPDIR', str(tmp))
    return raiz, tmp.resolve(), tmp_path / 'hogar'


@pytest.fixture
def sesion(entorno):
    m = TerminalManager('Edita.', home=entorno[2])
    yield m, m.runtime()
    m.close()


def llamar(rt, nombre, **args):
    return asyncio.run(rt.tools.call(nombre, args))


def test_crear_editar_y_leer_fuera_del_proyecto(entorno, sesion):
    raiz, tmp, _ = entorno
    m, rt = sesion
    assert m.temporal == tmp / ('alfalfa-tmp-' + m.task['id'])
    assert m.temporal.stat().st_mode & 0o777 == 0o700
    ruta = str(m.temporal / 'sub' / 'prueba.py')
    assert llamar(rt, 'write_file', path=ruta, content='a = 1\n', expected_sha256='NEW')['path'] == ruta
    assert llamar(rt, 'read_file', path=ruta)['text'] == 'a = 1\n'
    llamar(rt, 'edit_file', path=ruta, old='a = 1', new='a = 2', expected_sha256=digest(b'a = 1\n'))
    llamar(rt, 'apply_patch', input='*** Begin Patch\n*** Update File: ' + ruta + '\n@@\n-a = 2\n+a = 3\n*** End Patch')
    assert (m.temporal / 'sub' / 'prueba.py').read_text() == 'a = 3\n'
    # No es un cambio del proyecto, pero sí progreso.
    assert not rt.state.get('changes') and not rt.state.get('workspace_revision')
    assert rt.state['temporal_revision'] == 3
    assert subprocess.run(['git', 'status', '--porcelain'], cwd=raiz, capture_output=True, text=True).stdout == ''


def test_un_parche_mixto_solo_anota_lo_del_proyecto(sesion):
    m, rt = sesion
    llamar(rt, 'apply_patch', input='*** Begin Patch\n*** Add File: app.py\n+x\n*** Add File: '
           + str(m.temporal / 't.py') + '\n+y\n*** End Patch')
    assert [c['path'] for c in rt.state['changes']] == ['app.py']
    assert rt.state['workspace_revision'] == rt.state['temporal_revision'] == 1


def test_no_se_sale_de_la_carpeta_temporal(entorno, sesion):
    _, tmp, _ = entorno
    m, rt = sesion
    (tmp / 'ajeno').mkdir()
    (m.temporal / 'enlace').symlink_to(tmp / 'ajeno')
    os.link(_escribir(tmp / 'ajeno' / 'duro'), m.temporal / 'duro')
    for ruta in (tmp / 'ajeno' / 'x', m.temporal / '..' / 'ajeno' / 'x', m.temporal / 'enlace' / 'x',
                 m.temporal / '.env', str(m.temporal) + '-otra/x', m.temporal / 'duro'):
        with pytest.raises(ValueError):
            rt.tools.path(str(ruta), escritura=True, temporal=True)
    # Sin pedirlo (navegador, órdenes…), la carpeta temporal sigue cerrada.
    with pytest.raises(ValueError, match='alfalfa-tmp-'):
        rt.tools.path(str(m.temporal / 'x'))


def _escribir(ruta):
    ruta.write_text('x')
    return ruta


def test_si_una_orden_la_cambia_por_un_enlace_no_se_sigue(entorno, sesion):
    _, tmp, _ = entorno
    m, rt = sesion
    (tmp / 'ajeno').mkdir()
    (tmp / 'ajeno' / 'valioso').write_text('x')
    m.temporal.rmdir()
    m.temporal.symlink_to(tmp / 'ajeno')
    with pytest.raises(ValueError, match='enlace'):
        rt.tools.path(str(m.temporal / 'x'), escritura=True, temporal=True)
    temporales.borrar(m.task['id'])
    assert (tmp / 'ajeno' / 'valioso').exists()


def test_al_cerrar_solo_se_quita_vacia_y_al_reanudar_es_la_misma(entorno):
    _, _, hogar = entorno
    m = TerminalManager('Edita.', home=hogar)
    ident, carpeta = m.task['id'], m.temporal
    m.close()
    assert not carpeta.exists()
    m = TerminalManager('Sigue.', home=hogar, resume=ident)
    (carpeta / 'nota').write_text('x')
    m.close()
    assert (carpeta / 'nota').exists()
    m = TerminalManager('Sigue.', home=hogar, resume=ident)
    assert m.temporal == carpeta
    m.close()


def test_eliminar_la_sesion_la_borra(entorno, tmp_path, monkeypatch):
    _, _, hogar = entorno
    monkeypatch.setenv('HOME', str(tmp_path))
    m = TerminalManager('Edita.', home=hogar)
    (m.temporal / 'nota').write_text('x')
    with pytest.raises(ValueError):
        sesiones_espacio.a_la_papelera(m.directory, m.task['id'])
    assert m.temporal.exists()
    m.close()
    sesiones_espacio.a_la_papelera(m.directory, m.task['id'])
    assert not m.temporal.exists()


def test_limpieza_solo_de_las_viejas_cerradas_y_de_este_hogar(entorno):
    _, tmp, hogar = entorno
    m = TerminalManager('Edita.', home=hogar)
    (m.temporal / 'nota').write_text('x')
    ajena = tmp / 'alfalfa-tmp-deotrohogar'
    ajena.mkdir()
    sesiones, futuro = hogar / 'sesiones', time.time() + 8 * 86400
    temporales.limpiar(sesiones, ahora=futuro)
    assert m.temporal.exists()  # en uso
    m.close()
    temporales.limpiar(sesiones)
    assert m.temporal.exists()  # reciente
    temporales.limpiar(sesiones, ahora=futuro)
    assert not m.temporal.exists() and ajena.exists()


def test_el_manual_dice_la_ruta_y_sin_escritura_no_se_crea(entorno, sesion):
    m, rt = sesion
    assert str(m.temporal) in temporal_manual(m.temporal)
    assert '.tmp-alfalfa/' in temporal_manual(None)
    lector = TerminalManager('Lee.', home=entorno[2], read_only=True)
    assert lector.temporal is None
    lector.close()


def test_sesion_abierta_en_el_propio_temporal(entorno, monkeypatch):
    _, tmp, _ = entorno
    carpeta = temporales.abrir(tmp, 'abc')
    assert carpeta is None or not carpeta.is_relative_to(tmp)
    temporales.cerrar(carpeta)
