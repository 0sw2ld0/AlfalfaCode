"""Los worktrees de Git de las sesiones guardadas, con lo que ocupan: `--session-worktrees`.

Un worktree entra en la lista si:

- lo creó una cola en paralelo (`encargos.py`): la sesión que lanzó la cola guarda en
  `task.json` → `cola_encargos.encargos[*]` su `carpeta`, su `rama` y la `sesion` del encargo,
  y la carpeta vive en `$ALFALFA_HOME-worktrees/<cola>/<encargo>`;
- o una sesión trabaja dentro de él: su `cwd` está en un worktree enlazado de Git (su `.git` es
  un archivo `gitdir: …`, no una carpeta), lo creara AlfalfaCode o no.

Listar sólo lee: no llama a Git (la rama sale del `HEAD` del worktree). Lo que ocupa es lo que
hay en disco (bloques), sin seguir enlaces, como en `espacio.py`.

Quitar uno (`--remove-worktree RUTA`, el botón «Quitar» de la app) sigue la regla de la limpieza de
las colas (`encargos_worktrees`): sólo si está en esta lista, ninguna de sus sesiones está
trabajando o abierta, no tiene cambios ni archivos nuevos sin confirmar y sus commits siguen en
alguna rama. Nunca `--force`: Git vuelve a comprobarlo. La rama se queda, salvo la que creó una
cola (`alfalfa/cola-…`), que se borra con `-d` (Git se niega si tiene algo sin integrar).
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
from pathlib import Path

from ..encargos_worktrees import CONSERVADO, QUITADO, RAMA_CONSERVADA
from .espacio import IDENT, _marcas, _medir, _sesiones, _titulo, en_uso, tamano_legible

# Cuántas carpetas hacia arriba se busca el `.git` de un cwd.
MAX_SUBIDA = 40


def carpeta_de_worktrees(home):
    """`$ALFALFA_HOME-worktrees`: donde las colas en paralelo crean los suyos."""
    home = Path(home)
    return home.with_name(home.name + '-worktrees')


def _gitdir(raiz):
    """La carpeta de Git de un worktree enlazado (`.git` es un archivo), o None."""
    marca = Path(raiz) / '.git'
    try:
        if marca.is_symlink() or not marca.is_file():
            return None
        texto = marca.read_text(encoding='utf-8', errors='replace').strip()
    except OSError:
        return None
    if not texto.startswith('gitdir:'):
        return None
    ruta = Path(texto[len('gitdir:'):].strip())
    return ruta if ruta.is_absolute() else (Path(raiz) / ruta)


def raiz_worktree(cwd):
    """La raíz del worktree enlazado que contiene `cwd`, o None (repositorio principal o sin Git)."""
    try:
        actual = Path(cwd).expanduser().resolve()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    for _ in range(MAX_SUBIDA):
        marca = actual / '.git'
        if marca.is_dir() and not marca.is_symlink():
            return None
        if marca.exists() or marca.is_symlink():
            return actual if _gitdir(actual) is not None else None
        if actual.parent == actual:
            return None
        actual = actual.parent
    return None


def _rama(raiz):
    """`refs/heads/x` → `x`; con HEAD suelto, None."""
    gitdir = _gitdir(raiz)
    if gitdir is None:
        return None
    try:
        cabeza = (gitdir / 'HEAD').read_text(encoding='utf-8', errors='replace').strip()
    except OSError:
        return None
    return cabeza[len('ref: refs/heads/'):] if cabeza.startswith('ref: refs/heads/') else None


def _repositorio(raiz):
    """La carpeta del repositorio principal (`…/.git/worktrees/<n>` → `…`), o None."""
    gitdir = _gitdir(raiz)
    if gitdir is None or gitdir.parent.name != 'worktrees' or gitdir.parent.parent.name != '.git':
        return None
    return str(gitdir.parent.parent.parent)


def _tareas(home):
    """(carpeta, task.json, marcas.json) de cada sesión legible."""
    base = _sesiones(home)
    if not base.is_dir() or base.is_symlink():
        return
    for carpeta in base.iterdir():
        if not carpeta.is_dir() or carpeta.is_symlink() or not IDENT.fullmatch(carpeta.name):
            continue
        ruta = carpeta / 'task.json'
        try:
            if ruta.is_symlink():
                continue
            task = json.loads(ruta.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(task, dict):
            yield carpeta, task, _marcas(carpeta)


def listar(home, medir=True, interno=False):
    """Los worktrees de las sesiones, del que más ocupa al que menos. `interno` deja `_raiz_cola`
    (la carpeta del proyecto de la cola, para quitar uno cuya carpeta ya no existe)."""
    home = Path(home)
    filas, titulos = {}, {}

    def entrada(ruta):
        try:
            clave = str(Path(ruta).expanduser().resolve())
        except (OSError, RuntimeError, ValueError):
            clave = str(ruta)
        return filas.setdefault(clave, dict(ruta=clave, sesiones=[]))

    def ligar(fila, ident, papel):
        if not any(s['id'] == ident for s in fila['sesiones']):
            fila['sesiones'].append(dict(id=ident, papel=papel))

    tareas = list(_tareas(home))
    for carpeta, task, marcas in tareas:
        ident = carpeta.name
        titulos[ident] = dict(titulo=_titulo(task, marcas), estado=task.get('status')
                              if isinstance(task.get('status'), str) else None, en_uso=en_uso(carpeta),
                              archivada=marcas.get('archivada') is True)
        cwd = task.get('cwd')
        raiz = raiz_worktree(cwd) if isinstance(cwd, str) else None
        if raiz is not None:
            ligar(entrada(raiz), ident, 'trabaja')
    for carpeta, task, _ in tareas:
        cola = task.get('cola_encargos')
        if not isinstance(cola, dict) or not isinstance(cola.get('encargos'), list):
            continue
        for encargo in cola['encargos']:
            if not isinstance(encargo, dict) or not isinstance(encargo.get('carpeta'), str):
                continue
            fila = entrada(encargo['carpeta'])
            fila['cola'] = dict(sesion=carpeta.name, id=cola.get('id'))
            if isinstance(task.get('cwd'), str):
                fila['_raiz_cola'] = task['cwd']
            if isinstance(encargo.get('titulo'), str):
                fila['encargo'] = encargo['titulo']
            if isinstance(encargo.get('rama'), str):
                fila.setdefault('rama', encargo['rama'])
            limpieza = encargo.get('limpieza')
            if isinstance(limpieza, dict) and isinstance(limpieza.get('estado'), str):
                fila['limpieza'] = {k: limpieza[k] for k in ('estado', 'motivo') if isinstance(limpieza.get(k), str)}
            if isinstance(encargo.get('sesion'), str):
                ligar(fila, encargo['sesion'], 'encargo')
            ligar(fila, carpeta.name, 'cola')
    # Lo que quedó en la carpeta de las colas sin que ninguna sesión lo nombre (una sesión borrada).
    propias = carpeta_de_worktrees(home)
    if propias.is_dir() and not propias.is_symlink():
        for cola in propias.iterdir():
            if not cola.is_dir() or cola.is_symlink():
                continue
            for carpeta in cola.iterdir():
                if carpeta.is_dir() and not carpeta.is_symlink():
                    entrada(carpeta)
    resultado = []
    for fila in filas.values():
        ruta = Path(fila['ruta'])
        fila['existe'] = ruta.is_dir() and not ruta.is_symlink()
        if not fila['existe'] and (fila.get('limpieza') or {}).get('estado') == QUITADO:
            continue  # la cola (o «Quitar») ya lo quitó: sólo queda su nombre en task.json
        fila['de_alfalfa'] = propias.resolve() in ruta.parents if propias.exists() else False
        if fila['existe']:
            rama = _rama(ruta)
            if rama:
                fila['rama'] = rama
            repositorio = _repositorio(ruta)
            if repositorio:
                fila['repositorio'] = repositorio
        fila['bytes'] = _medir(ruta)[0] if fila['existe'] and medir else 0
        for sesion in fila['sesiones']:
            datos = titulos.get(sesion['id'])
            sesion['existe'] = datos is not None
            if datos:
                sesion.update({k: v for k, v in datos.items() if v is not None})
        fila['sin_sesion'] = not any(s['existe'] for s in fila['sesiones'])
        resultado.append(fila)
    resultado.sort(key=lambda f: (-f['bytes'], f['ruta']))
    if not interno:
        for fila in resultado:
            fila.pop('_raiz_cola', None)
    return resultado


def _quitar_carpeta(carpeta, fila):
    """(estado, motivo): quita el worktree si no guarda nada que no esté ya en una rama."""
    from ..encargos_worktrees import _correr, _registros, _sin_confirmar
    repo = fila.get('repositorio') or fila.get('_raiz_cola')
    if not repo or not Path(repo).is_dir():
        return CONSERVADO, 'no se encuentra el repositorio al que pertenece'
    repo = Path(repo).resolve()
    registro = _registros(repo).get(str(carpeta))
    if registro is not None and 'locked' in registro:
        return CONSERVADO, 'el worktree está bloqueado (git worktree lock)'
    if fila['existe']:
        if registro is None or _gitdir(carpeta) is None:
            return CONSERVADO, 'la carpeta no es un worktree registrado de ' + str(repo)
        comun = _correr(repo, 'rev-parse', '--path-format=absolute', '--git-common-dir')[1]
        propio = _correr(carpeta, 'rev-parse', '--path-format=absolute', '--git-common-dir')[1]
        if not comun or not propio or Path(propio).resolve() != Path(comun).resolve():
            return CONSERVADO, 'la carpeta no pertenece a ' + str(repo)
        pendiente = _sin_confirmar(carpeta)
        if pendiente:
            return CONSERVADO, pendiente
        # Con HEAD suelto, sus commits sólo los guarda el worktree: que estén en alguna rama o etiqueta.
        codigo, sueltos, error = _correr(carpeta, 'rev-list', '--count', 'HEAD', '--not', '--branches', '--tags',
                                         '--remotes')
        if codigo or not sueltos.isdigit():
            return CONSERVADO, 'Git no pudo comprobar sus commits (' + (error or 'sin detalle')[:200] + ')'
        if int(sueltos):
            return CONSERVADO, ('tiene ' + sueltos + (' commit' if sueltos == '1' else ' commits')
                                + ' que no están en ninguna rama (HEAD suelto)')
    if registro is not None:
        codigo, _, error = _correr(repo, 'worktree', 'remove', str(carpeta))
        if codigo:
            return CONSERVADO, 'Git no quitó el worktree: ' + (error or 'operación rechazada')[:300]
    rama = fila.get('rama')
    if fila.get('de_alfalfa') and isinstance(rama, str) and rama.startswith('alfalfa/cola-'):
        try:
            carpeta.parent.rmdir()  # la carpeta de la cola, sólo si ya está vacía
        except OSError:
            pass
        codigo, sha, _ = _correr(repo, 'rev-parse', '--verify', '-q', 'refs/heads/' + rama)
        if codigo == 0 and sha:
            codigo, _, error = _correr(repo, 'branch', '-d', rama)
            if codigo:
                return RAMA_CONSERVADA, 'se quitó el worktree, pero Git conserva la rama: ' + (error or '')[:300]
    return QUITADO, None


def _anotar_en_cola(home, fila, estado, motivo):
    """Apunta en el task.json de la cola que ya se quitó, para que no vuelva a salir. Sólo con el
    cerrojo de esa sesión libre: si la abren justo ahora, no se pisa su task.json."""
    from ..proveedores.nativo.herramientas import atomic_json
    ident = (fila.get('cola') or {}).get('sesion')
    if not isinstance(ident, str) or not IDENT.fullmatch(ident):
        return
    carpeta = _sesiones(home) / ident
    try:
        cerrojo = os.open(carpeta / 'lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError:
        return
    try:
        fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ruta = carpeta / 'task.json'
        task = json.loads(ruta.read_text())
        for encargo in (task.get('cola_encargos') or {}).get('encargos') or []:
            if (isinstance(encargo, dict) and isinstance(encargo.get('carpeta'), str)
                    and str(Path(encargo['carpeta']).expanduser().resolve()) == fila['ruta']):
                encargo['limpieza'] = dict(estado=estado, motivo=motivo or 'quitado desde Almacenamiento')
        atomic_json(ruta, task)
    except (OSError, ValueError, AttributeError):
        pass
    finally:
        os.close(cerrojo)


def quitar(home, ruta):
    """Quita un worktree de la lista si no guarda trabajo propio. Devuelve ruta, estado y motivo."""
    try:
        clave = str(Path(ruta).expanduser().resolve())
    except (OSError, RuntimeError, ValueError):
        clave = str(ruta)
    fila = next((f for f in listar(home, medir=False, interno=True) if f['ruta'] == clave), None)
    if fila is None:
        raise ValueError('Esa carpeta no es un worktree de las sesiones de AlfalfaCode.')
    ocupada = next((s for s in fila['sesiones'] if s.get('en_uso')), None)
    if ocupada:
        estado, motivo = CONSERVADO, ('la sesión «' + (ocupada.get('titulo') or ocupada['id'])
                                      + '» está trabajando o abierta; ciérrala antes')
    else:
        import subprocess
        try:
            estado, motivo = _quitar_carpeta(Path(clave), fila)
        except (OSError, subprocess.SubprocessError) as exc:
            estado, motivo = CONSERVADO, 'no se pudo comprobar: ' + str(exc)[:300]
        if estado != CONSERVADO:
            _anotar_en_cola(home, fila, estado, motivo)
    resultado = dict(ruta=clave, estado=estado)
    if motivo:
        resultado['motivo'] = motivo
    if fila.get('rama'):
        resultado['rama'] = fila['rama']
    return resultado


def argumentos(grupo):
    grupo.add_argument('--session-worktrees', '--worktrees-sesiones', dest='worktrees_sesiones', action='store_true',
                       help='Los worktrees de Git de las sesiones: lo que ocupa cada uno, su rama y a qué '
                            'sesión está ligado')
    grupo.add_argument('--remove-worktree', '--quitar-worktree', dest='quitar_worktree', metavar='RUTA',
                       help='Quitar ese worktree de las sesiones si no guarda trabajo sin confirmar ni commits '
                            'fuera de una rama (nunca a la fuerza)')


def pedida(args):
    return bool(getattr(args, 'worktrees_sesiones', False) or getattr(args, 'quitar_worktree', None))


def orden(args, home, salida=None):
    """`--session-worktrees`; devuelve el código de salida."""
    from ..stdio import Transport
    salida = salida or sys.stdout
    if getattr(args, 'quitar_worktree', None):
        return _orden_quitar(args, home, salida)
    filas = listar(home)
    total = sum(f['bytes'] for f in filas)
    if getattr(args, 'json', False):
        Transport(salida).emit('worktrees_sesiones', worktrees=filas, total=total)
        return 0
    if not filas:
        print('Ninguna sesión tiene un worktree.', file=salida)
        return 0
    for f in filas:
        estado = '' if f['existe'] else '  (la carpeta ya no existe)'
        print(f"{tamano_legible(f['bytes']):>9}  {f['ruta']}{estado}", file=salida)
        if f.get('rama'):
            print(f"           rama {f['rama']}", file=salida)
        for s in f['sesiones']:
            nombre = s.get('titulo') or 'sin título'
            papel = {'cola': 'lanzó la cola', 'encargo': 'encargo de la cola', 'trabaja': 'trabaja aquí'}[s['papel']]
            if not s['existe']:
                nombre += ' (ya no existe)'
            print(f"           sesión {s['id']} · {nombre} · {papel}", file=salida)
        if f['sin_sesion']:
            print('           ninguna sesión guardada lo usa', file=salida)
    n = len(filas)
    print(f"{n} {'worktree' if n == 1 else 'worktrees'}: {tamano_legible(total)}.", file=salida)
    return 0


def _orden_quitar(args, home, salida):
    from ..stdio import Transport
    json_ = getattr(args, 'json', False)
    try:
        resultado = quitar(home, args.quitar_worktree)
    except ValueError as exc:
        if json_:
            Transport(salida).emit('error', texto=str(exc))
        else:
            print('AlfalfaCode · Error: ' + str(exc), file=sys.stderr)
        return 1
    if json_:
        Transport(salida).emit('worktree_quitado', **resultado)
    elif resultado['estado'] == QUITADO:
        print('Quitado: ' + resultado['ruta'], file=salida)
    else:
        print(('Quitado, pero ' if resultado['estado'] == RAMA_CONSERVADA else 'Se conserva: ')
              + resultado.get('motivo', ''), file=salida)
    return 1 if resultado['estado'] == CONSERVADO else 0
