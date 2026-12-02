"""La carpeta temporal de cada sesión, fuera del proyecto.

Como Codex, los guiones de prueba, registros y copias del agente van al temporal del sistema y no al repo: antes se
dejaban en `.tmp-alfalfa/`, que nadie borraba y salía en `git status`. Cada sesión tiene la suya,
`$TMPDIR/alfalfa-tmp-<sesión>` (o en el temporal común si `$TMPDIR` no vale), sólo del usuario (0700). El sandbox ya
deja escribir ahí a las órdenes; las herramientas de archivos la abren con `WorkspaceTools.path(…, temporal=True)`.

Se borra al eliminar la sesión y, si lleva `DIAS` días sin cambios, al abrir otra. Al cerrar la sesión sólo se quita
si está vacía, porque una sesión se puede reanudar.
"""
from __future__ import annotations

import fcntl
import os
import re
import shutil
import stat
import time
from pathlib import Path

__all__ = ['DIAS', 'PREFIJO', 'abrir', 'borrar', 'cerrar', 'limpiar', 'segura']

PREFIJO = 'alfalfa-tmp-'
DIAS = 7
_IDENT = re.compile(r'[A-Za-z0-9_-]{1,80}')


def segura(carpeta):
    """¿Es una carpeta de verdad (no un enlace) y del usuario? Se mira en cada uso: una orden del sandbox puede
    cambiarla por un enlace a otro sitio."""
    try:
        info = os.lstat(carpeta)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and os.path.realpath(carpeta) == str(carpeta)


def abrir(cwd, ident):
    """Crea (o reencuentra) la carpeta temporal de la sesión; None si no hay dónde ponerla."""
    from .contenido_externo import raices_temporales
    raiz = Path(cwd).resolve()
    if not _IDENT.fullmatch(str(ident)):
        return None
    for base in raices_temporales(raiz):
        carpeta = Path(base) / (PREFIJO + ident)
        if carpeta.is_relative_to(raiz):
            continue  # La sesión se abrió en el propio temporal: no hay un «fuera» que ofrecer ahí.
        try:
            carpeta.mkdir(mode=0o700, exist_ok=True)
            if segura(carpeta):
                carpeta.chmod(0o700)
                return carpeta
        except OSError:
            continue
    return None


def cerrar(carpeta):
    """Al cerrar la sesión: fuera si está vacía; con algo dentro se queda para reanudarla."""
    if carpeta is not None and segura(carpeta):
        try:
            os.rmdir(carpeta)
        except OSError:
            pass


def _bases():
    # En macOS /tmp es /private/tmp: los mismos temporales que abre el sandbox.
    return list(dict.fromkeys(os.path.realpath(b) for b in (os.environ.get('TMPDIR'), '/tmp')
                              if b and os.path.isabs(b)))


def borrar(ident):
    """Borra la carpeta temporal de una sesión eliminada."""
    if not _IDENT.fullmatch(str(ident)):
        return
    for base in _bases():
        carpeta = Path(base) / (PREFIJO + ident)
        if segura(carpeta):
            shutil.rmtree(carpeta, ignore_errors=True)


def _reciente(carpeta, limite):
    """¿Hay algo dentro (o la propia carpeta) cambiado después de `limite`? Para en el primero."""
    if os.lstat(carpeta).st_mtime >= limite:
        return True
    for raiz, carpetas, archivos in os.walk(carpeta, followlinks=False):
        for nombre in carpetas + archivos:
            try:
                if os.lstat(os.path.join(raiz, nombre)).st_mtime >= limite:
                    return True
            except OSError:
                continue
    return False


def limpiar(sesiones, ahora=None):
    """Borra las carpetas de sesiones de este hogar sin cambios en `DIAS` días y que nadie usa.

    Sólo las de sesiones que están en `sesiones`, con su cerrojo tomado mientras se borra: de otra no se puede
    saber si está trabajando (puede ser de otro ALFALFA_HOME)."""
    limite = (time.time() if ahora is None else ahora) - DIAS * 86400
    for base in _bases():
        try:
            nombres = [n for n in os.listdir(base) if n.startswith(PREFIJO)]
        except OSError:
            continue
        for nombre in nombres:
            ident, carpeta = nombre[len(PREFIJO):], Path(base) / nombre
            if not _IDENT.fullmatch(ident) or not segura(carpeta):
                continue
            try:
                cerrojo = os.open(Path(sesiones) / ident / 'lock', os.O_RDWR | os.O_NOFOLLOW)
            except OSError:
                continue
            try:
                fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if not _reciente(carpeta, limite):
                    shutil.rmtree(carpeta, ignore_errors=True)
            except OSError:
                pass
            finally:
                os.close(cerrojo)
