"""Dominios a los que las órdenes del sandbox pueden conectarse sin preguntar (proxy_red.py).

Tres alcances, los mismos que el permiso de un sitio del navegador:
- una vez: sólo la orden que preguntó (lo recuerda su proxy, no se guarda aquí);
- sesión: el resto de la sesión del motor;
- proyecto: siempre en esta carpeta, en el hogar de AlfalfaCode (`red/dominios/<sha256 de la carpeta>.json`),
  nunca en el proyecto, que el agente puede escribir.

El permiso es del dominio exacto y vale para cualquier puerto, como `allowedDomains` del sandbox de
Claude Code. El proyecto puede aprobar dominios de antemano y bloquear otros en `.alfalfa/ajustes.json`
(`red.dominios.permitidos` y `red.dominios.bloqueados`; bloquear gana). Ese archivo lo escribe una persona:
el sandbox no deja que las órdenes escriban en `.alfalfa/` y las herramientas de archivos no lo editan.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .proxy_red import MAX_DOMINIOS, normalizar_host

UNA_VEZ, SESION, PROYECTO = 'una_vez', 'sesion', 'proyecto'
ALCANCES = (UNA_VEZ, SESION, PROYECTO)


def lista(valores):
    if not isinstance(valores, list) or len(valores) > MAX_DOMINIOS:
        raise ValueError('La lista admite hasta ' + str(MAX_DOMINIOS) + ' dominios.')
    return sorted({normalizar_host(v) for v in valores})


def _leer(ruta):
    try:
        with open(ruta, 'rb') as stream:
            valor = json.loads(stream.read(65537).decode('utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, UnicodeError):
        return {}
    return valor if isinstance(valor, dict) else {}


class Dominios:
    def __init__(self, home, root):
        self.home, self.root = Path(home), Path(root).resolve()
        ident = hashlib.sha256(os.fsencode(self.root)).hexdigest()
        self.path = self.home / 'red' / 'dominios' / (ident + '.json')
        self.sesion = set()

    def guardados(self):
        try:
            return lista(_leer(self.path).get('permitidos', []))
        except ValueError:
            return []

    def _del_proyecto(self, clave):
        red = _leer(self.root / '.alfalfa' / 'ajustes.json').get('red', {})
        dominios = red.get('dominios', {}) if isinstance(red, dict) else {}
        try:
            return set(lista(dominios.get(clave, []))) if isinstance(dominios, dict) else set()
        except ValueError:
            return set()

    def bloqueados(self):
        return self._del_proyecto('bloqueados')

    def preaprobados(self):
        """Los que el proyecto aprueba de antemano (`red.dominios.permitidos`)."""
        return self._del_proyecto('permitidos')

    def permitido(self, host):
        return host in self.sesion or host in self.guardados() or host in self.preaprobados()

    def conceder(self, host, alcance):
        host = normalizar_host(host)
        if alcance == SESION:
            if len(self.sesion) >= MAX_DOMINIOS:
                raise ValueError('La sesión ya tiene ' + str(MAX_DOMINIOS) + ' dominios aprobados.')
            self.sesion.add(host)
        elif alcance == PROYECTO:
            permitidos = sorted(set(self.guardados()) | {host})
            if len(permitidos) > MAX_DOMINIOS:
                raise ValueError('El proyecto ya tiene ' + str(MAX_DOMINIOS) + ' dominios aprobados.')
            self._guardar({'permitidos': permitidos})
        elif alcance != UNA_VEZ:
            raise ValueError('Alcance de permiso de dominio desconocido.')

    def _guardar(self, valor):
        from ..terminal import private_directory
        for carpeta in (self.home, self.home / 'red', self.path.parent):
            private_directory(carpeta)
        contenido = (json.dumps(valor, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
        temporal = self.path.with_suffix('.tmp')
        fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(contenido)
            os.replace(temporal, self.path)
        finally:
            temporal.unlink(missing_ok=True)


def de(runtime):
    """Los dominios de la sesión de este runtime (uno por motor y carpeta)."""
    manager = runtime.manager
    por_carpeta = getattr(manager, '_dominios_red', None)
    if por_carpeta is None:
        por_carpeta = manager._dominios_red = {}
    root = Path(runtime.tools.root).resolve()
    if root not in por_carpeta:
        por_carpeta[root] = Dominios(getattr(manager, 'home', Path.home() / '.alfalfa'), root)
    return por_carpeta[root]
