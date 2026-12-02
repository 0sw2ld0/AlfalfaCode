# AlfalfaCode.app autónoma

`build-app.sh` hace una app que funciona sin el repositorio: quien la descarga abre el DMG,
la arrastra a Aplicaciones y la abre. Después no se instala nada más: ni clonar, ni un `.venv`,
ni pip, ni las herramientas de línea de órdenes de Apple.

```bash
cd alfalfa-mac
./build-app.sh              # dist/AlfalfaCode.app (Developer ID si hay certificado; si no, ad hoc)
./publicar.sh --local       # dist/AlfalfaCode-<versión>-local.dmg, ad hoc y sin notarizar: sólo este Mac
CONFIGURACION=debug ./publicar.sh --local  # el mismo DMG local con una app de depuración
./publicar.sh               # dist/AlfalfaCode-<versión>.dmg firmado, notarizado y grapado,
                            # dist/version.json y el bottle de Homebrew de la CLI
```

Del mismo DMG salen también la CLI de Homebrew y la de `curl … | sh`. Están más abajo,
en «Instalar en una orden».

## Qué lleva dentro

```
AlfalfaCode.app/Contents/
  MacOS/AlfalfaCode                 la app de Mac (SwiftUI)
  Helpers/alfalfa-firma-<huella>    firmante.swift ya compilado (Secure Enclave, proveedor Alfalfa)
  Helpers/alfalfa-apps-<huella>     ayudante.swift ya compilado (inventario y compatibilidad)
  Helpers/alfalfa-desktop         AlfalfaDesktop 0.1.1 (control de ventanas y cursor)
  Helpers/alfalfabrowser          AlfalfaBrowser autónomo 0.8.0, macOS arm64 (o x64 en la de Intel)
  Resources/AppIcon.icns
  Resources/motor/alfalfa           lanzador: python3 -I -B -m alfalfa.terminal
  Resources/motor/bin/rg            ripgrep 15.2.0 oficial (fijado por huella), al final del PATH
  Resources/motor/sin-herramientas/git  delante en el PATH sólo si faltan las herramientas de Apple
  Resources/motor/licencias/        licencias de lo que va dentro y no es nuestro
  Resources/motor/python/           CPython 3.13 de uv (python-build-standalone)
      lib/python3.13/site-packages/ alfalfa, httpx, mcp, jsonschema, cuysearch… (motor-requisitos.txt)
```

- La app busca el motor en este orden (`Launcher.locate`): `ALFALFA_REPO/scripts/alfalfa` si
  esa variable existe (modo desarrollo con la app empaquetada), el del bundle, y por último
  `scripts/alfalfa` subiendo desde el ejecutable (la app compilada con `swift run` en un clon).
- El motor nunca escribe en el bundle: el bytecode va compilado con huella
  (`--invalidation-mode unchecked-hash`), el lanzador usa `-B`, y `alfalfa --actualizar` no
  instala nada dentro de la app. `build-app.sh` lo comprueba al final.
- `-I` aísla el Python: no lee `PYTHONPATH` ni el site del usuario, y no pone la carpeta del
  proyecto en `sys.path` (un `json.py` del proyecto no se importaría).
- Las versiones de las dependencias están fijadas en `motor-requisitos.txt` (se versiona).
  `REGENERAR_REQUISITOS=1 ./build-app.sh` las actualiza.
- `distribucion/cuybrowser.sh` fija la versión de AlfalfaBrowser y la huella SHA-256 del
  binario original. El ensamblado comprueba la huella antes de firmar y vuelve a probar
  el ayudante firmado. Los avisos de AlfalfaBrowser, sus dependencias y Bun van en
  `motor/licencias/cuybrowser`.
- `distribucion/alfalfadesktop.sh` fija la versión y las huellas de AlfalfaDesktop para Apple Silicon
  e Intel. Se conserva la firma oficial de Developer ID. La versión va en `AlfalfaDesktopVersion`
  del Info.plist y las licencias en `motor/licencias/alfalfadesktop`. Los instaladores de la CLI copian
  el ayudante a `Helpers/alfalfa-desktop` y comprueban la firma y la versión.
- Las preferencias de la app compilada con `swift run` (dominio `AlfalfaCode`) se copian una
  vez al de la app empaquetada (`com.cuycoders.alfalfacode`).

## Apple Silicon e Intel: un DMG para cada uno

No hay app universal. El Python de uv no se publica en versión universal: hacerla a mano
obliga a unir con `lipo` el intérprete, `libpython` y cada extensión nativa (pydantic-core,
rpds-py, cryptography, cffi) de dos instalaciones distintas. En su lugar, los mismos guiones
hacen dos apps:

- `./publicar.sh` → `AlfalfaCode-<versión>.dmg` (arm64), como siempre.
- `ARQ=x86_64 ./publicar.sh` → `AlfalfaCode-<versión>-intel.dmg`, `AlfalfaCode-intel.dmg`,
  `version-intel.json` y `alfalfa-<versión>.sonoma.bottle.tar.gz`, para la misma release
  (el guion enseña el `gh release upload`). La app sale en `dist/x86_64/`.

Con `ARQ=x86_64`, `build-app.sh` usa el Python `cpython-…-macos-x86_64-none`, el
`alfalfabrowser-macos-x64`, el ripgrep `x86_64-apple-darwin` (los dos fijados por huella),
`swift build --arch x86_64` y los ayudantes con `-target x86_64-apple-macos14`, y fija el motor
con `motor-requisitos-x86_64.txt`: las mismas versiones que `motor-requisitos.txt` salvo
`cryptography`, que desde la 49 sólo publica ruedas de Mac para arm64. En Intel se queda en la
48.0.1, la última con rueda universal2 (llega con `mcp` por `pyjwt[crypto]`; el motor la usa
para firmar fuera del Mac). Cuando haya que subirla, toca compilarla o dejar la app de Intel.
Al final comprueba que **todos**
los binarios son del procesador pedido, y arranca el motor; en un Mac con Apple Silicon lo hace
con Rosetta (si falta: `softwareupdate --install-rosetta`).

Cada app se queda en su procesador:

- **El actualizador** de la app lee `version.json` en Apple Silicon y `version-intel.json` en
  Intel (`AppUpdatePolicy.feed`). Además rechaza un DMG cuyo ejecutable no corre aquí
  (`runsHere`). Una release sin `version-intel.json` no es un error para la app de Intel:
  simplemente no hay nada nuevo para ella.
- **`instalar.sh`** elige el feed por el procesador del Mac (bajo Rosetta, en un Apple Silicon,
  sigue eligiendo Apple Silicon) y comprueba con `file` que la app del DMG es la de este Mac.
- **`alfalfa --actualizar`** de la CLI suelta (curl) mira `version-intel.json` si el motor es el
  x86_64 de macOS (`actualizacion.feed_release`).
- **Homebrew** sigue siendo sólo para Apple Silicon. El bottle de Intel ya sale de
  `publicar.sh` (`BOTELLA_ETIQUETA=sonoma` en `botella.sh`), pero el cask, la fórmula y
  `actualizar-tap.sh` todavía no lo usan.

Límites en Intel: macOS 26 es el último que corre en Intel, Ollama local va muy lento y el
Secure Enclave del proveedor Alfalfa sólo existe en los Mac Intel con chip T2 (sin él,
`firmante.swift` dice que este Mac no lo tiene y el código de cortesía no se activa).

## Firma y notarización

Se firma de dentro hacia fuera: las bibliotecas (`.so`, `.dylib`), después los ejecutables
(el Python con `Motor.entitlements` y los ayudantes) y al final la app con
`AlfalfaCode.entitlements`. Con «Developer ID Application» cada binario lleva hardened runtime
y sello de tiempo, que es lo que pide la notarización. El Python no necesita desactivar la
validación de bibliotecas: todas sus extensiones van firmadas por el mismo equipo.

Sólo el ayudante AlfalfaBrowser recibe las dos excepciones de JavaScriptCore en
`CuyBrowser.entitlements`. Su identificador de firma es
`com.cuycoders.alfalfacode.cuybrowser`. La app declara la versión instalada en
`AlfalfaBrowserVersion` de su Info.plist firmado. Tras firmar y notarizar con
Developer ID, se comprueban la app y su ayudante.

```bash
codesign --verify --deep --strict dist/AlfalfaCode.app
codesign --verify --strict dist/AlfalfaCode.app/Contents/Helpers/alfalfabrowser
spctl --assess --type execute --verbose=2 dist/AlfalfaCode.app
```

`publicar.sh` sigue el modelo de CuyCleaner: notariza y grapa la app, hace el DMG con un acceso
a Aplicaciones, lo firma, lo notariza, lo grapa y lo comprueba con `spctl`. La credencial de
notarytool se guarda una vez en el llavero con el nombre `AlfalfaCode`.
En el Mac de publicación esa credencial no existe todavía. Hoy se notariza con la de
CuyCleaner, que es del mismo equipo:

```bash
PERFIL=CuyCleaner ./publicar.sh
```

## Qué necesita el motor del Mac de quien lo usa

Nada que haya que instalar después de copiar la app.

| Qué | Cómo va | Si falta |
|---|---|---|
| Python y dependencias (`cuysearch` incluida) | Dentro, en `motor/python`. | — |
| `firmante.swift`, `ayudante.swift` | Compilados al empaquetar, en `Contents/Helpers`; el motor los usa antes de intentar compilar. | — (en un clon sin `swiftc` fallan con «necesita swiftc») |
| Perfiles `*.sbpl` de Seatbelt | Dentro del paquete `alfalfa`; `sandbox-exec` es parte de macOS. `build-app.sh` comprueba que están. | — |
| `rg` | Dentro, en `motor/bin`, al final del PATH: si el usuario tiene el suyo, se usa el suyo. Funciona dentro del sandbox. | — |
| `git` | No va dentro (ver abajo). | Sin las herramientas de Apple, `/usr/bin/git` es un atajo que abre el diálogo de macOS para instalarlas. Para que eso no pase, el lanzador pone delante `sin-herramientas/git`: usa otro git del PATH si existe (Homebrew) y, si no, falla con un aviso claro. El agente lo sabe desde el principio (`- Git: no está en este Mac` en su contexto) y trabaja sin ramas ni commits (si aun así llama a `/usr/bin/git` con la ruta entera, ese atajo puede abrir el diálogo). La app no ejecuta `/usr/bin/git` en ese caso y el panel Entorno dice «git no está en este Mac». |
| `codex` | No va dentro. | AlfalfaCode.app nunca lo usa: sólo una aplicación que integra el motor y registra `ajustes.vision_delegada` (Chiyo) delega en él la visión, y si falta lo dice («requiere Codex instalado»). |
| Ollama | — | Sin Ollama, se configura OpenAI o el servicio Alfalfa en Ajustes ▸ Proveedores. |

Las herramientas propias de cada proyecto (Xcode, `swift`, `node`, `python3`…) no son del
motor: si el agente las necesita, son las del usuario.

La app abre cada sesión con `alfalfa --pacai` (PACAI 0.3). Salida de emergencia, sin tocar la interfaz:
`defaults write com.cuycoders.alfalfacode ProtocoloMotor stdio` vuelve a `--stdio` v2 en las sesiones que se abran
después (`defaults delete com.cuycoders.alfalfacode ProtocoloMotor` lo deshace).

### Llevar git dentro (propuesta)

Lo que de verdad quita el requisito es compilar git al empaquetar, como `rg` pero desde su
fuente oficial (kernel.org, fijada por huella): reubicable (`RUNTIME_PREFIX`), sólo con
bibliotecas de macOS (CommonCrypto y el curl del sistema), con `git-credential-osxkeychain` y un
`etc/gitconfig` que lo usa. Coste: unos 15–25 MB más, un par de minutos de compilación (en
caché), y vigilar las versiones de seguridad de git en cada publicación. Es GPL-2.0: va como
programa aparte, con su licencia y el enlace a su fuente exacta.

## Actualizaciones

La app empaquetada se actualiza sola, con el mismo esquema que CuyCleaner
(`Sources/AlfalfaKit/AppUpdate.swift` las reglas, `Sources/AlfalfaCode/AppUpdater.swift` la parte
con interfaz):

1. Al abrirse, como mucho una vez cada 20 horas, lee
   `https://github.com/yuntakit/AlfalfaCode/releases/latest/download/version.json`
   (también desde Ajustes ▸ Actualizaciones o el menú «Buscar actualización»).
2. Si hay una versión más nueva, ofrece «Omitir esta versión», «Más tarde» o «Instalar y reiniciar».
3. Descarga el DMG (sólo de las releases de yuntakit/AlfalfaCode por https), comprueba la huella
   SHA-256 de `version.json`, la firma (`codesign --verify --deep --strict`), que el equipo sea
   FZ8TW9AWLE, el identificador y la versión del `Info.plist`, y la notarización (`spctl`).
4. Copia la app nueva junto a la instalada, cierra, la cambia y la vuelve a abrir. Si algo falla
   no se toca la instalada. Si macOS abrió la app desde una copia temporal (App Translocation)
   explica que hay que moverla a Aplicaciones con Finder.

`publicar.sh` escribe `dist/version.json` y el bottle, y enseña la orden `gh release create`
que sube el DMG, ese archivo y el bottle a la release (que tiene que quedar como «Latest»).
Las notas salen de `NOTAS-VERSION.txt`.

### Con Homebrew

El cask declara `auto_updates true`, así que el actualizador de la app y Homebrew no se
pelean:

- La app instalada con `brew install --cask` se actualiza sola, igual que la del DMG. El
  cask la deja en Aplicaciones con tu usuario como dueño, así que puede cambiarla.
- `brew upgrade` no la toca. `brew upgrade --greedy` (o `--greedy-auto-updates`) sí, y
  compara con la versión con que **Homebrew** la instaló (`brew list --versions`), no con
  la que trajo el actualizador. Si el tap va por detrás de la app, la reinstala en la
  versión del tap, es decir, la baja de versión. Por ejemplo: brew instaló la 1.0, el
  actualizador la subió a 1.2 y el tap está en 1.1. Por eso el tap tiene que seguir a
  cada release (lo hace `tap.yml`). Si pasa, el actualizador la vuelve a subir al
  abrirla.
- `brew uninstall --cask alfalfacode` la quita aunque la haya cambiado el actualizador.
- En Ajustes ▸ Actualizaciones, una app instalada con Homebrew (`Caskroom/alfalfacode`)
  lo dice.

La CLI de la fórmula no se cambia sola: `alfalfa --actualizar` dice `brew upgrade alfalfa`.

Para probar el circuito sin GitHub: un `version.json` local que apunte a un DMG local y
`open AlfalfaCode.app --env ALFALFA_ACTUALIZACION_FEED=file:///ruta/version.json --args -actualizarAhora`.
Sólo se acepta un feed `file://`, y con él sólo un DMG local.

Desde el clon (`swift run`) no cambia nada: `alfalfa --actualizar` actualiza el repositorio.

## Instalar en una orden: Homebrew y `curl … | sh`

Ninguna de las dos compila nada. Copian el motor de la app (`Contents/Resources/motor`)
y los ayudantes (`Contents/Helpers`) de la app del DMG publicado a una carpeta que no es
un `.app`, con la misma forma, y dejan al lado un archivo `instalacion` (`curl` o `brew`
y la versión). `empaquetado.py` lo reconoce: usa los ayudantes ya compilados, y
`actualizacion.py` sabe quién actualiza esa copia.

AlfalfaBrowser queda en `~/.local/share/alfalfa/Helpers/alfalfabrowser` o
`$(brew --prefix)/opt/alfalfa/libexec/Helpers/alfalfabrowser`. Si el DMG declara AlfalfaBrowser,
el instalador y el bottle comprueban su firma y versión antes de copiarlo. Los DMG
anteriores siguen funcionando. Chromium se obtiene aparte si hace falta y la persona
lo autoriza.

| | Dónde | Comprueba | Se actualiza con |
|---|---|---|---|
| `brew install --cask 0sw2ld0/tap/alfalfacode` | `/Applications/AlfalfaCode.app` | sha256 del cask y Gatekeeper (cuarentena) | el actualizador de la app |
| `brew install 0sw2ld0/tap/alfalfa` | `$(brew --prefix)/opt/alfalfa/libexec` | sha256 del bottle | `brew upgrade alfalfa` |
| `curl -fsSL https://alfalfacode.cuycoders.dev/instalar.sh \| sh` | `~/.local/share/alfalfa`, `~/.local/bin/alfalfa` | sha256 de `version.json`, firma del equipo, identificador, versión y notarización | `alfalfa --actualizar` (vuelve a pasar `instalar.sh`) |

### El tap

Los archivos viven aquí, en `distribucion/homebrew` (`Casks/alfalfacode.rb`,
`Formula/alfalfa.rb`, `README.md`). Se copian al repositorio público
`0sw2ld0/homebrew-tap`, que Homebrew llama `0sw2ld0/tap`.

- **El cask** baja `AlfalfaCode-<versión>.dmg` de la release, con su sha256.
- **La fórmula** baja el **bottle** `alfalfa-<versión>.arm64_sonoma.bottle.tar.gz`, que
  hace `distribucion/botella.sh` con el motor del DMG tal cual y va en la misma release.
  - Se declara `cellar: :any_skip_relocation`, y eso tiene dos efectos. Homebrew lo
    vierte sin reescribir los binarios, así que el Python sigue firmado por el equipo,
    con hardened runtime. Y no pide las herramientas de línea de órdenes al día.
  - Sirve en Sonoma y en cualquier macOS posterior.
  - El `install` de la fórmula (`--build-from-source`) deja lo mismo, pero ese camino sí
    tiene problemas. Homebrew reescribe el identificador de los `.so` de Rust (`@rpath`)
    y los firma ad hoc, y el Python con runtime del equipo no los cargaría, así que
    `install` firma el motor ad hoc. AlfalfaBrowser conserva su firma original porque sólo
    enlaza bibliotecas de macOS. Además Homebrew exige las CLT al día.

`distribucion/actualizar-tap.sh <versión> [clon del tap]` pone el cask y la fórmula en
una release publicada:

1. Baja `version.json` y el DMG y comprueba la huella.
2. Toma la huella del bottle de la release, o lo hace si falta (con `--subir-botella`
   también lo sube).
3. Escribe la versión, la URL y las huellas.

No hace commit ni push. Se niega a escribir en un clon del tap si el bottle no está en la
release, porque la fórmula de ese tap no se podría instalar. En las plantillas del
repositorio sólo avisa.

El tap `0sw2ld0/homebrew-tap` existe desde v0.99.2, la primera release con bottle. Las
plantillas de `distribucion/homebrew` apuntan a esa versión. Cada release lleva además una
copia del DMG llamada `AlfalfaCode.dmg`: el botón «Descargar para Mac» de la web enlaza a
`releases/latest/download/AlfalfaCode.dmg` (`publicar.sh` la deja en `dist/`). La de Intel se
llama `AlfalfaCode-intel.dmg`; la web aún no la enlaza.

`.github/workflows/tap.yml` lo hace solo al publicar una release, o a mano con su versión:

1. Hace el bottle si falta y lo sube.
2. Clona `0sw2ld0/homebrew-tap` con el secreto `TAP_TOKEN`, escribe los archivos, hace
   commit y push.

`TAP_TOKEN` es un token de grano fino con «Contents: read and write» sólo sobre ese
repositorio. Sin él, el workflow deja los archivos como artefacto y no empuja nada.

Para probar sin publicar, usa un tap local y URLs `file://`. Así se probó con la release
v0.99.1:

```bash
brew tap-new alfalfa-pruebas/local --no-git
TRABAJO=/tmp/tap DMG=AlfalfaCode-X.dmg VERSION_JSON=version.json distribucion/actualizar-tap.sh X /tmp/tap-prueba
# copiar Casks/ y Formula/ a $(brew --repository)/Library/Taps/alfalfa-pruebas/homebrew-local,
# cambiando url/root_url por file://, y:
brew install alfalfa-pruebas/local/alfalfa
brew install --cask --appdir=/tmp/Apps alfalfa-pruebas/local/alfalfacode
brew untap alfalfa-pruebas/local
```

`brew test` y `--build-from-source` necesitan las CLT al día. Sin ellas fallan antes de
empezar, aunque el bottle se instale bien.

### `instalar.sh`

`alfalfa/instalar.sh` viaja en el paquete, y por eso está dentro del motor y
`alfalfa --actualizar` puede volver a pasarlo. La web lo sirve en
`https://alfalfacode.cuycoders.dev/instalar.sh` y se copia del repositorio en cada versión
que lo cambie.

Sólo usa lo que trae macOS: `curl`, `shasum`, `hdiutil`, `codesign`, `spctl`, `plutil` y
`ditto`. No necesita sudo. Todo va dentro de `main()`, así que una descarga cortada no
ejecuta nada.

- Si algo falla, la copia anterior no se toca: la nueva se coloca con `mv` al final.
- No pisa un `~/.local/bin/alfalfa` que no instaló él.
- `--desinstalar` quita sólo lo suyo, incluidas las líneas marcadas de `~/.zshrc`.
- Para probarlo con un DMG local, `ALFALFA_FEED=file:///…/version.json`. Con ese feed
  sólo acepta un DMG `file://` y no exige la notarización.

### Orden al publicar

1. `PERFIL=CuyCleaner ./publicar.sh` (mientras no exista la credencial `AlfalfaCode`) y la
   orden `gh release create` que enseña: DMG, `version.json` y bottle.
2. El workflow `tap.yml` pone el tap en esa versión, o lo haces a mano con
   `actualizar-tap.sh`.
3. Si `alfalfa/instalar.sh` cambió, cópialo a la web (`alfalfacode.cuycoders.dev/instalar.sh`).

Las versiones anteriores a esta (0.99.1 y antes) no traen `instalacion` en
`empaquetado.py`. Su CLI suelta no sabe quién la instaló, y `alfalfa --actualizar`
intentaría reinstalarla con pip. Por eso el tap y la orden de `curl` de la web conviene
publicarlos a partir de la primera release que incluya este cambio.

