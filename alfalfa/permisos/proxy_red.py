"""Proxy HTTP por el que salen a internet las órdenes del sandbox, con permiso por dominio.

Como el proxy del sandbox de Claude Code: la orden corre en Seatbelt sin más red que el puerto de
este proxy (`(remote ip "localhost:PUERTO")`) y con HTTP_PROXY, HTTPS_PROXY y ALL_PROXY apuntando a
él. El proxy corre en el arnés, fuera del sandbox, y antes de abrir cada conexión pregunta por el
dominio con `decidir(host, puerto)`. Un dominio ya decidido en esta orden no vuelve a preguntar, y
varias conexiones simultáneas al mismo dominio esperan una sola respuesta.

- CONNECT host:puerto (HTTPS y cualquier túnel): se abre el túnel y se copian los bytes sin mirarlos.
- Petición con URL absoluta (HTTP en claro): se reenvía en forma de origen, sin las cabeceras
  `Proxy-*`, y con `Connection: close` para que una conexión no cambie de dominio por el camino.

Un nombre que resuelve a esta máquina (loopback, enlace local o 0.0.0.0) no se abre por el permiso
de ese nombre: sólo pidiendo la dirección (`127.0.0.1`) o `localhost`, que el usuario ve tal cual.
Lo que no habla HTTP con proxy (ssh, sockets propios) sigue sin red; para eso está `needs_network`.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import idna

LIMITE_CABECERA = 64 * 1024
TIEMPO_CABECERA = 30.0
TIEMPO_CONEXION = 30.0
TROZO = 64 * 1024
MAX_DOMINIOS = 200
_LOCALES = ('localhost',)


def normalizar_host(host):
    """Host en minúsculas y ASCII (IDNA), sin punto final ni corchetes; ValueError si no vale."""
    if not isinstance(host, str):
        raise ValueError('Host no válido.')
    host = host.strip().lower().rstrip('.')
    if host.startswith('[') and host.endswith(']'):
        host = host[1:-1]
    if not host or len(host) > 253 or any(ord(c) < 33 or c in '/\\@%?#' for c in host):
        raise ValueError('Host no válido.')
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    try:
        return idna.encode(host, uts46=True, transitional=False).decode('ascii')
    except (idna.IDNAError, UnicodeError):
        raise ValueError('Host no válido.') from None


def _es_ip(host):
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _separar(objetivo):
    """`host:puerto` de un CONNECT (con corchetes en IPv6)."""
    if objetivo.startswith('['):
        host, _, resto = objetivo[1:].partition(']')
        puerto = resto[1:] if resto.startswith(':') else ''
    else:
        host, _, puerto = objetivo.rpartition(':')
    if not puerto.isdigit() or not 1 <= int(puerto) <= 65535:
        raise ValueError('Puerto no válido.')
    return normalizar_host(host), int(puerto)


async def _copiar(lector, escritor):
    try:
        while True:
            datos = await lector.read(TROZO)
            if not datos:
                break
            escritor.write(datos)
            await escritor.drain()
        if escritor.can_write_eof():
            escritor.write_eof()
    except (ConnectionError, OSError, RuntimeError):
        escritor.close()


def _cerrar(escritor):
    try:
        escritor.close()
    except (ConnectionError, OSError, RuntimeError):
        pass


class ProxyDeDominios:
    """Un proxy por orden: abre un puerto en 127.0.0.1 y lo cierra al acabar la orden."""

    def __init__(self, decidir):
        self._decidir = decidir
        self._decisiones = {}
        self._tareas = set()
        self._servidor = None
        self.puerto = None

    async def abrir(self):
        self._servidor = await asyncio.start_server(self._atender, '127.0.0.1', 0, limit=LIMITE_CABECERA)
        self.puerto = self._servidor.sockets[0].getsockname()[1]
        return self

    async def cerrar(self):
        if self._servidor is None:
            return
        self._servidor.close()
        for tarea in list(self._tareas):
            tarea.cancel()
        await asyncio.gather(*self._tareas, return_exceptions=True)
        for decision in self._decisiones.values():
            decision.cancel()
        self._servidor = None

    def entorno(self):
        """Variables que llevan a curl, git, pip, uv, npm, Python y Node hasta el proxy."""
        url = 'http://127.0.0.1:' + str(self.puerto)
        env = {nombre: url for nombre in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                                          'http_proxy', 'https_proxy', 'all_proxy')}
        # Vacío a propósito: también 127.0.0.1 pasa por el proxy (directo, el sandbox lo corta).
        env.update(NO_PROXY='', no_proxy='', NODE_USE_ENV_PROXY='1')
        return env

    def dominios(self):
        """Lo decidido en esta orden: {'permitidos': [...], 'denegados': [...]}."""
        hechas = {host: d.result() for host, d in self._decisiones.items()
                  if d.done() and not d.cancelled() and d.exception() is None}
        return {'permitidos': sorted(h for h, ok in hechas.items() if ok),
                'denegados': sorted(h for h, ok in hechas.items() if not ok)}

    async def _permitido(self, host, puerto):
        decision = self._decisiones.get(host)
        if decision is None:
            if len(self._decisiones) >= MAX_DOMINIOS:
                return False
            decision = self._decisiones[host] = asyncio.ensure_future(self._preguntar(host, puerto))
        return await asyncio.shield(decision)

    async def _preguntar(self, host, puerto):
        try:
            return await self._decidir(host, puerto) is True
        except ValueError:
            return False

    async def _destino(self, host, puerto):
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, puerto, type=socket.SOCK_STREAM)
        propio = _es_ip(host) or host in _LOCALES
        ultimo = None
        for _, _, _, _, direccion in infos:
            ip = ipaddress.ip_address(direccion[0])
            if not propio and (ip.is_loopback or ip.is_link_local or ip.is_unspecified):
                ultimo = OSError(host + ' resuelve a una dirección de esta máquina; pide ' + str(ip)
                                 + ' por su dirección.')
                continue
            try:
                return await asyncio.wait_for(asyncio.open_connection(direccion[0], puerto), TIEMPO_CONEXION)
            except (OSError, asyncio.TimeoutError) as exc:
                ultimo = exc if isinstance(exc, OSError) else OSError('Sin respuesta de ' + host)
        raise ultimo or OSError('No se encontró ' + host)

    @staticmethod
    def _responder(escritor, codigo, texto):
        cuerpo = (texto + '\n').encode('utf-8')
        escritor.write(('HTTP/1.1 ' + codigo + '\r\nContent-Type: text/plain; charset=utf-8\r\n'
                        'Content-Length: ' + str(len(cuerpo)) + '\r\nConnection: close\r\n\r\n').encode('ascii')
                       + cuerpo)

    async def _atender(self, lector, escritor):
        tarea = asyncio.current_task()
        self._tareas.add(tarea)
        destino = None
        try:
            try:
                cabecera = await asyncio.wait_for(lector.readuntil(b'\r\n\r\n'), TIEMPO_CABECERA)
                lineas = cabecera.decode('latin-1').split('\r\n')
                metodo, objetivo, version = lineas[0].split(' ')
                if not version.startswith('HTTP/1.'):
                    raise ValueError()
                if metodo == 'CONNECT':
                    host, puerto = _separar(objetivo)
                    reenviar = None
                else:
                    url = urlsplit(objetivo)
                    if url.scheme != 'http' or not url.hostname:
                        raise ValueError()
                    host, puerto = normalizar_host(url.hostname), url.port or 80
                    ruta = (url.path or '/') + ('?' + url.query if url.query else '')
                    cabeceras = [linea for linea in lineas[1:] if linea and not linea.lower().startswith(
                        ('proxy-', 'connection:', 'keep-alive:'))]
                    reenviar = ('\r\n'.join([metodo + ' ' + ruta + ' ' + version, *cabeceras, 'Connection: close'])
                                + '\r\n\r\n').encode('latin-1')
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
                return
            except (ValueError, UnicodeError):
                self._responder(escritor, '400 Bad Request', 'AlfalfaCode: petición de proxy no válida.')
                return
            if not await self._permitido(host, puerto):
                self._responder(escritor, '403 Forbidden', 'AlfalfaCode: no hay permiso para conectarse a '
                                + host + '.')
                return
            try:
                destino_lector, destino = await self._destino(host, puerto)
            except OSError as exc:
                self._responder(escritor, '502 Bad Gateway', 'AlfalfaCode: no se pudo conectar con ' + host
                                + ': ' + (str(exc) or type(exc).__name__))
                return
            if reenviar is None:
                escritor.write(b'HTTP/1.1 200 Connection established\r\n\r\n')
            else:
                destino.write(reenviar)
            await asyncio.gather(_copiar(lector, destino), _copiar(destino_lector, escritor))
        except asyncio.CancelledError:
            pass
        finally:
            if destino is not None:
                _cerrar(destino)
            try:
                await escritor.drain()
            except (ConnectionError, OSError, RuntimeError):
                pass
            _cerrar(escritor)
            self._tareas.discard(tarea)
