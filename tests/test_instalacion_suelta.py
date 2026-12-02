"""La CLI suelta: instalar.sh (curl) y la fórmula de Homebrew copian el motor de la app fuera de ella."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from alfalfa import actualizacion as act
from alfalfa import empaquetado

RAIZ = Path(__file__).resolve().parents[1]
INSTALADOR = RAIZ / 'alfalfa' / 'instalar.sh'
# Instalar (no desinstalar) empieza por comprobar el Mac: baja y verifica el DMG firmado de la app.
solo_mac = pytest.mark.skipif(sys.platform != 'darwin',
                              reason='instalar.sh instala la app de Mac (DMG firmado): fuera de macOS se usa pipx')


def _suelta(tmp_path, quien='curl', version='0.99.0'):
    """La forma que dejan instalar.sh y la fórmula: <raiz>/{Resources/motor, Helpers, instalacion}."""
    raiz = tmp_path / 'share' / 'alfalfa'
    paquete = raiz / 'Resources' / 'motor' / 'python' / 'lib' / 'python3.13' / 'site-packages' / 'alfalfa'
    paquete.mkdir(parents=True)
    (raiz / 'Helpers').mkdir()
    (raiz / 'instalacion').write_text(f'{quien}\n{version}\n')
    return raiz, paquete


def test_reconoce_la_cli_de_curl_y_la_de_brew(tmp_path):
    for quien in ('curl', 'brew'):
        raiz, paquete = _suelta(tmp_path / quien, quien)
        assert empaquetado.contenidos(paquete) == raiz
        assert empaquetado.instalacion(paquete) == quien
        assert not empaquetado.en_la_app(paquete)
        assert empaquetado.empaquetado(paquete)


def test_sin_marca_o_con_una_rara_no_es_una_instalacion(tmp_path):
    raiz, paquete = _suelta(tmp_path)
    (raiz / 'instalacion').write_text('pip\n')
    assert empaquetado.instalacion(paquete) is None
    (raiz / 'instalacion').unlink()
    assert empaquetado.contenidos(paquete) is None
    assert not empaquetado.empaquetado(paquete)


def test_la_app_sigue_siendo_la_app(tmp_path):
    paquete = (tmp_path / 'AlfalfaCode.app' / 'Contents' / 'Resources' / 'motor' / 'python' / 'lib'
               / 'python3.13' / 'site-packages' / 'alfalfa')
    paquete.mkdir(parents=True)
    assert empaquetado.instalacion(paquete) == 'app'
    assert empaquetado.en_la_app(paquete)


def test_la_cli_suelta_usa_sus_ayudantes_compilados(tmp_path):
    raiz, paquete = _suelta(tmp_path)
    ayudante = raiz / 'Helpers' / 'alfalfa-firma-abc'
    ayudante.write_text('#!/bin/sh\n')
    os.chmod(ayudante, 0o755)
    assert empaquetado.ayudante('alfalfa-firma-abc', paquete) == ayudante


@pytest.fixture
def ultima(monkeypatch):
    monkeypatch.setattr(act, 'ultima_version_https', lambda url: 'v0.3.0')
    monkeypatch.setattr(act, 'ultima_release', lambda get=None: 'v0.3.0')


def test_curl_compara_con_la_ultima_release_y_no_con_las_etiquetas(monkeypatch):
    # Una etiqueta sin release todavía no la puede instalar instalar.sh.
    monkeypatch.setattr(act, 'ultima_version_https', lambda url: 'v0.4.0')
    monkeypatch.setattr(act, 'ultima_release', lambda get=None: 'v0.3.0')
    assert act.buscar(instalada='0.3.0', instalacion='curl')['hay_nueva'] is False
    assert act.buscar(instalada='0.3.0', instalacion='brew')['hay_nueva'] is True


class _R:
    def __init__(self, codigo, datos=None):
        self.status_code, self._datos = codigo, datos

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')

    def json(self):
        return self._datos


def test_ultima_release_lee_version_json():
    pedidas = []

    def get(url, **kw):
        pedidas.append(url)
        return _R(200, {'version': '0.99.1'})
    assert act.ultima_release(get) == 'v0.99.1'
    assert pedidas == ['https://github.com/yuntakit/AlfalfaCode/releases/latest/download/version.json']
    assert act.ultima_release(lambda url, **kw: _R(404)) is None
    assert act.ultima_release(lambda url, **kw: _R(200, {'version': 'rara'})) is None
    with pytest.raises(act.ErrorDeActualizacion):
        act.ultima_release(lambda url, **kw: _R(500))


def test_brew_dice_que_se_actualiza_con_brew(ultima):
    info = act.buscar(instalada='0.2.0', instalacion='brew')
    assert info['hay_nueva'] and info['instalacion'] == 'brew' and info['orden'] == 'brew upgrade alfalfa'
    assert '`brew upgrade alfalfa`' in act.texto(dict(info, actualizado=False))
    with pytest.raises(act.ErrorDeActualizacion, match='brew upgrade alfalfa'):
        act.actualizar(instalada='0.2.0', instalacion='brew')


def test_curl_vuelve_a_pasar_instalar_sh_en_su_prefijo(ultima, tmp_path, monkeypatch):
    raiz, _ = _suelta(tmp_path / 'prefijo')
    monkeypatch.setattr(empaquetado, 'contenidos', lambda paquete=None: raiz)
    marca = tmp_path / 'llamado'
    guion = tmp_path / 'instalar.sh'
    guion.write_text(f'#!/bin/sh\necho "$ALFALFA_PREFIJO" > "{marca}"\n')
    r = act.actualizar(instalada='0.2.0', instalacion='curl', instalador=guion)
    assert r['actualizado'] and r['ultima'] == '0.3.0'
    assert marca.read_text().strip() == str(tmp_path / 'prefijo')


def test_curl_explica_si_el_instalador_falla(ultima, tmp_path, monkeypatch):
    raiz, _ = _suelta(tmp_path)
    monkeypatch.setattr(empaquetado, 'contenidos', lambda paquete=None: raiz)
    guion = tmp_path / 'instalar.sh'
    guion.write_text('#!/bin/sh\necho "✗ AlfalfaCode: la huella del DMG no coincide" >&2\nexit 1\n')
    with pytest.raises(act.ErrorDeActualizacion, match='huella del DMG'):
        act.actualizar(instalada='0.2.0', instalacion='curl', instalador=guion)


def test_curl_sin_version_nueva_no_reinstala(ultima, tmp_path):
    guion = tmp_path / 'no-se-llama.sh'
    r = act.actualizar(instalada='0.3.0', instalacion='curl', instalador=guion)
    assert not r['actualizado']


def test_instalar_sh_viaja_en_el_paquete():
    assert INSTALADOR.is_file()
    assert 'alfalfa' in (RAIZ / 'pyproject.toml').read_text().split('[tool.setuptools.package-data]')[1]
    assert subprocess.run(['sh', '-n', str(INSTALADOR)]).returncode == 0


def _sh(home, *args, **env):
    return subprocess.run(['sh', str(INSTALADOR), *args], capture_output=True, text=True,
                          env={'HOME': str(home), 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'SHELL': '/bin/zsh', **env})


def test_desinstalar_quita_lo_suyo_y_deja_lo_demas(tmp_path):
    home = tmp_path / 'home'
    raiz = home / '.local' / 'share' / 'alfalfa'
    (raiz / 'Resources').mkdir(parents=True)
    (raiz / 'instalacion').write_text('curl\n0.99.0\n')
    bin_ = home / '.local' / 'bin'
    bin_.mkdir(parents=True)
    (bin_ / 'alfalfa').write_text('#!/bin/sh\n# AlfalfaCode: lo dejó instalar.sh (https://alfalfacode.cuycoders.dev)\n')
    (bin_ / 'otra').write_text('mía\n')
    (home / '.alfalfa').mkdir()
    (home / '.zshrc').write_text('alias ll=ls\n\n# AlfalfaCode (instalar.sh)\nexport PATH="$HOME/.local/bin:$PATH"\n'
                                 'export EDITOR=vim\n')
    r = _sh(home, '--desinstalar')
    assert r.returncode == 0, r.stderr
    assert not raiz.exists() and not (bin_ / 'alfalfa').exists()
    assert (bin_ / 'otra').exists() and (home / '.alfalfa').exists()
    assert (home / '.zshrc').read_text() == 'alias ll=ls\nexport EDITOR=vim\n'


def test_desinstalar_no_toca_lo_que_no_instalo(tmp_path):
    home = tmp_path / 'home'
    raiz = home / '.local' / 'share' / 'alfalfa'
    raiz.mkdir(parents=True)
    (raiz / 'algo').write_text('de otro\n')
    r = _sh(home, '--desinstalar')
    assert r.returncode != 0 and 'no se toca' in r.stderr
    assert (raiz / 'algo').exists()


@solo_mac
def test_no_pisa_un_alfalfa_ajeno(tmp_path):
    home = tmp_path / 'home'
    (home / '.local' / 'bin').mkdir(parents=True)
    (home / '.local' / 'bin' / 'alfalfa').write_text('#!/bin/sh\necho pip\n')
    r = _sh(home)
    assert r.returncode != 0 and 'no instaló este guion' in r.stderr


@solo_mac
def test_rechaza_un_feed_que_no_es_https_ni_file(tmp_path):
    r = _sh(tmp_path, ALFALFA_FEED='http://example.com/version.json')
    assert r.returncode != 0 and 'https:// o file://' in r.stderr


@solo_mac
def test_rechaza_una_huella_que_no_coincide(tmp_path):
    dmg = tmp_path / 'AlfalfaCode-9.9.9.dmg'
    dmg.write_bytes(b'no es un dmg')
    feed = tmp_path / 'version.json'
    feed.write_text('{"version": "9.9.9", "url": "file://%s", "sha256": "%s"}' % (dmg, '0' * 64))
    r = _sh(tmp_path / 'home', ALFALFA_FEED='file://' + str(feed))
    assert r.returncode != 0 and 'huella del DMG no coincide' in r.stderr
    assert not (tmp_path / 'home' / '.local' / 'share' / 'alfalfa').exists()


@solo_mac
def test_con_feed_local_solo_vale_un_dmg_local(tmp_path):
    feed = tmp_path / 'version.json'
    feed.write_text('{"version": "9.9.9", "url": "https://evil.example/x.dmg", "sha256": "%s"}' % ('0' * 64))
    r = _sh(tmp_path / 'home', ALFALFA_FEED='file://' + str(feed))
    assert r.returncode != 0 and 'sólo vale un DMG file://' in r.stderr


def test_en_linux_dice_como_instalar_el_motor_con_pipx(tmp_path):
    """Antes decía «sólo funciona en macOS»; el motor funciona en Linux, instalado con pipx."""
    bin_ = tmp_path / 'bin'
    bin_.mkdir()
    (bin_ / 'uname').write_text('#!/bin/sh\necho Linux\n')
    (bin_ / 'uname').chmod(0o755)
    r = _sh(tmp_path / 'home', PATH=str(bin_) + ':/usr/bin:/bin:/usr/sbin:/sbin')
    assert r.returncode != 0
    assert 'pipx install' in r.stderr and 'bubblewrap' in r.stderr and 'docs/USO.md#linux' in r.stderr
    assert not (tmp_path / 'home' / '.local').exists()


def test_cada_motor_mira_la_release_de_su_procesador():
    assert act.feed_release('darwin', 'arm64') == act.FEED_RELEASE
    assert act.feed_release('darwin', 'x86_64') == act.FEED_RELEASE_INTEL
    assert act.FEED_RELEASE_INTEL.endswith('/version-intel.json')
    # En Linux x86_64 no hay DMG: el feed no cambia.
    assert act.feed_release('linux', 'x86_64') == act.FEED_RELEASE
    pedidas = []

    def get(url, **kw):
        pedidas.append(url)
        return _R(404)
    # Una release sin la versión de Intel: para el motor de Intel no hay nada nuevo.
    assert act.ultima_release(get, feed=act.FEED_RELEASE_INTEL) is None
    assert pedidas == [act.FEED_RELEASE_INTEL]
