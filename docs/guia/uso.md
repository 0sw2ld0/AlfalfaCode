# Uso diario

```bash
alfalfa --model deepseek-v4.1-flash:cloud "corrige la prueba que falla"
alfalfa --sessions
alfalfa --resume ID "sigue"
alfalfa --fork ID --turn T "prueba otra solución"
alfalfa --rewind ID --turn T          # conversación y código a antes de ese mensaje
alfalfa --redo ID                   # devuelve el código que quitó el último deshacer
alfalfa --check-command git push
```

## Opciones de cada mensaje

Bajo cada mensaje tuyo la app muestra hace cuánto lo enviaste y tres botones, como
en Claude: copiarlo; **volver** a él; y **bifurcar**, que abre una sesión nueva con
la conversación hasta ese mensaje y su respuesta (`--fork-only ID --turn T`; los
archivos no cambian).

## Enlaces a archivos en las respuestas

En la app, un clic en un enlace a un archivo lo abre con su app predeterminada, y una carpeta se abre
en el Finder. Valen rutas absolutas, `~/`, relativas a la carpeta de la sesión y con línea
(`src/App.swift:12`, que abre el archivo sin saltar a la línea). El clic derecho da más opciones:
Abrir archivo, Abrir en la app predeterminada, Abrir con, Guardar como…, Copiar ruta, Copiar
contenido del archivo y Mostrar en el Finder.

Los enlaces los escribe el modelo, así que un clic no lanza apps ni scripts (una página HTML sí se
abre en el navegador, con su JavaScript):

- Un script (`.command`, `.sh`, `.py`…), un acceso directo o un perfil de texto se abre para leerlo, en
  el editor de texto. Cuenta el archivo de verdad, no el nombre de un enlace simbólico.
- Una app, un instalador, un `.zip`, un documento con macros (`.docm`, `.xlsm`) o un binario desconocido
  no se abre: el clic lo enseña en el Finder y el menú lo explica.
- No se ofrecen terminales ni apps que estén en la carpeta de la sesión o en las temporales.

«Copiar contenido» sale con texto UTF-8 e imágenes de hasta 10 MB. Si el archivo ya no existe, el menú lo
dice y sólo deja copiar la ruta. Los enlaces web funcionan como siempre.

## Órdenes con «/»

Como en Codex, escribir «/» en el cuadro de la app abre un menú de órdenes que se
filtra por prefijo: ↑↓ para moverse, ↩ para ejecutar, ⇥ para completar y Esc para
cerrar. Las que no valen en ese momento salen atenuadas, por ejemplo `/revisar`
con un turno en marcha. También aceptan su nombre en inglés (`/model`, `/compact`,
`/init`…).

`/nuevo`, `/modelo`, `/esfuerzo`, `/compactar`, `/contexto`, `/estado`, `/revisar`,
`/inicializar` (crea un AGENTS.md, como `/init` de Codex), `/renombrar`, `/fijar`,
`/bifurcar`, `/archivar`, `/copiar`, `/exportar` (la conversación en Markdown),
`/aprender` (ver [Habilidades y memoria](habilidades.md)) y `/detener`. Lo que empieza por «/» y no es una orden, como una ruta, se envía como
mensaje normal. Las órdenes del proyecto de OpenCode y Claude Code también salen en el
menú (ver [Venir de OpenCode, Codex o Claude Code](migrar.md)).

## Cargar un chat de Ollama

Como `/import` de Codex, que trae chats de Claude Code: en la app, «Cargar chat de
Ollama» (en Nuevo encargo) lista los chats de la app de Ollama y copia el elegido
en una sesión nueva de la carpeta actual. Sus mensajes de usuario y asistente
quedan como contexto, y el siguiente mensaje la continúa. Desde la terminal:

```bash
alfalfa --ollama-chats
alfalfa --import-ollama ID_DEL_CHAT
alfalfa --resume SESION "sigue desde aquí"
```

La base de Ollama (`~/Library/Application Support/Ollama/db.sqlite`) sólo se lee:
conexión de solo lectura, `query_only` y una transacción que se deshace al final.
La lista sólo enseña títulos y recuentos. No se traen imágenes adjuntas,
herramientas ni respuestas a medio escribir.
