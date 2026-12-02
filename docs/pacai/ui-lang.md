# PACAI UI Lang

PACAI UI Lang es el formato que usa el modelo en AlfalfaCode para escribir las pantallas del perfil `ui`.
Cada línea describe un nodo de la interfaz. El motor valida el árbol con el catálogo del cliente y envía
la pantalla como `pacai.ui/1`.

Consulta la [guía ilustrada](https://docs.pacai.dev/ui-lang.html), la [especificación del perfil](perfil-ui.md)
y la [implementación del formato](../../alfalfa/pacai/ui_lang.py).

- [1. Qué es y dónde vive](#1-qué-es-y-dónde-vive)
- [2. Sintaxis](#2-sintaxis)
- [3. Cambios sobre una pantalla](#3-cambios-sobre-una-pantalla)
- [4. Lo que el motor arregla solo y lo que rechaza](#4-lo-que-el-motor-arregla-solo-y-lo-que-rechaza)
- [5. Streaming](#5-streaming)
- [6. Mediciones frente a PACAI JSON](#6-mediciones-frente-a-pacai-json)
- [7. Cómo repetirlo](#7-cómo-repetirlo)
- [8. Lo que no se ha probado](#8-lo-que-no-se-ha-probado)

## 1. Qué es y dónde vive

```text
 modelo ──UI Lang o JSON──▶ motor alfalfa ──PACAI · pacai.ui/1──▶ app (Mac, VS Code, web)
                              traduce, valida,                      dibuja
                              repara lo seguro,
                              pone la revisión
```

- **PACAI** es el protocolo entre el motor y las apps.
- **`pacai.ui/1`** es el formato de las pantallas de su perfil `ui`: una lista de nodos de un catálogo (12
  componentes base más los que declare la app).
- **PACAI UI Lang** es otra forma de escribir esos nodos. Sólo existe entre el modelo y el motor: la app nunca
  la ve.

**El nombre.** Hasta el 28 de noviembre de 2026 estos documentos, los scripts y los datos del benchmark lo llamaban
«PACAI UI Lang 3». El 3 venía de la 3.ª lluvia de ideas que lo propuso, no de una versión: nunca hubo un 1 ni un 2
públicos. Es el mismo formato, y la valla sigue siendo `pacai-ui-lang`. La «versión 3» que aún nombra `ui_lang.py`
es la forma interna de escribir cambios sobre una pantalla.

**Cuándo se usa.** Desde la 0.99.57 el motor la enseña a todos los modelos. `MODELOS_MEDIDOS`, en `ui_lang.py`, sólo
dice con cuáles se midió y cumple el criterio de adopción: **GPT-6 Luna** y **Claude Haiku 5.5**. `ALFALFA_PACAI_UI_LANG=0` la apaga con todos y vuelve el manual en JSON con ejemplos;
`ALFALFA_PACAI_UI_LANG=1` enciende además las piezas declarativas. El modelo no elige el formato: lo decide el motor
en cada inferencia.

El tablero de CuyMercado ocupa 146 tokens en UI Lang y 308 en PACAI JSON, con `o200k_base`.

## 2. Sintaxis

Una pantalla va en un bloque con valla `pacai-ui-lang` y el nombre de la vista:

````text
```pacai-ui-lang view=palta
root Card "Palta Hass" meta="hoy · fruta" > nota,ver
nota Text "Sube un 3 % esta semana."
ver Button "Ver historial" variant=primary @press={"send":"ver_historial"}
```
````

Cada línea es un nodo, en orden de arriba abajo desde `root`:

```text
id Componente ["posicional"] clave=valor … @evento={acción} > hijo,hijo
```

| Pieza | Qué es | Ejemplo |
|---|---|---|
| `id` | En minúsculas, `a-z`, `0-9` y `_`. El primero es `root`. | `c_subieron` |
| `Componente` | Del catálogo (base o de la app). | `Stat` |
| `"posicional"` | Una cadena JSON justo detrás del componente: la prop que declara el catálogo (`Text.text`, `Card.title`, `Button.label`, `Panel.title`…). | `Text "Hola"` |
| `clave=valor` | Valor JSON (`"texto"`, números, `true`, listas, objetos), un enum como palabra suelta, o `$clave` para leer el estado. | `columns=4`, `style=caption`, `query={"tipo":"totales","campo":"subieron"}`, `name=$moneda` |
| `@evento=` | Las acciones del nodo: `send`, `set` u `open_url`. | `@press={"send":"ver_historial"}` |
| `> a,b` | Los hijos, en orden. | `> filtros,cifras` |

**El tablero de CuyMercado**, el que usan las pruebas (`tests/test_pacai_ui_lang.py`):

```text
root Stack direction=vertical gap=medium > filtros,cifras,p_bajo,fuente
filtros Filters
cifras Grid columns=4 > c_subieron,c_bajaron
c_subieron Stat "Subieron" icon=subio query={"tipo":"totales","campo":"subieron"}
c_bajaron Stat "Bajaron" icon=bajo query={"tipo":"totales","campo":"bajaron"}
p_bajo Panel "Lo que más bajó" > bajo_top
bajo_top PriceBars query={"tipo":"productos","orden":"baja","limite":6}
fuente Text "Fuente: MIDAGRI · Gran Mercado Mayorista de Lima." style=caption
```

El motor lo traduce **exacto** al JSON de `pacai.ui/1`, y vuelve
(`test_el_tablero_se_traduce_exacto_al_json_de_hoy_y_vuelve`). Por ejemplo, la línea `c_subieron` queda así:

```json
{"id":"c_subieron","component":"Stat","props":{"label":"Subieron","icon":"subio",
 "period":{"$":"periodo"},"family":{"$":"familia"},"query":{"tipo":"totales","campo":"subieron"}}}
```

**Herencia.** El catálogo puede declarar `inherit`: `Stat`, `Filters`, `PriceBars` y `PriceLines` leen
`period={"$":"periodo"}` y `family={"$":"familia"}` sin que el modelo lo escriba. Un valor explícito gana
(`test_un_valor_explicito_gana_a_la_herencia`).

**Campos y estado.** `$clave` es un enlace al estado de la pantalla
(`test_valores_json_enums_y_enlaces`):

```text
n Input "Cantidad" name=cantidad kind=number min=1 max=500 step=1 required=true placeholder="p. ej. 20"
t Text $moneda style=caption
```

## 3. Cambios sobre una pantalla

Para cambiar una pantalla, el modelo manda otro bloque con el mismo `view=`. Si la vista ya existe, es un cambio
contra la última revisión que el motor le enseñó. **El modelo nunca escribe `rev`**: la pone el motor.

| Línea | Efecto |
|---|---|
| `id Comp …` | Si el id es nuevo, lo añade; si existe, lo **sustituye entero**, con sus hijos tras `>`. |
| `-id` (o `- id`) | Lo borra, lo quita de su padre y se lleva lo que sólo colgaba de él. |

Un hijo que la línea del padre deja fuera también se va, y una línea idéntica a lo que ya hay no cuenta. El cambio
se aplica entero o nada.

```text
p_bajo Panel "Bajas e historial" > bajo_top,bajo_hist
bajo_hist PriceLines query={"tipo":"historial","productos":["palta","limon"]}
```

Esto cambia el título del panel y le añade un gráfico al final
(`test_el_patch_del_tablero_cambia_titulo_y_anade_al_final`). Reordenar y borrar se hace en la misma línea:

```text
root Stack direction=vertical gap=medium > fuente,cifras,filtros,p_bajo
-p_bajo
```

## 4. Lo que el motor arregla solo y lo que rechaza

El motor no adivina. Una línea que no cumple el catálogo se rechaza y se le pide al modelo que la corrija, una sola
vez y con todos los errores juntos. Sólo arregla lo que nunca cambia lo pedido, y lo deja anotado en las
reparaciones:

| Reparación | Ejemplo | Prueba |
|---|---|---|
| **La raíz con otro nombre.** Si la primera línea es un contenedor que no cuelga de nadie, pasa a llamarse `root`. | `raiz Stack … > foto,nota` | `test_una_raiz_con_otro_nombre_se_llama_root` |
| **Un alta sin raíz.** Un `Stack` vertical nuevo envuelve los nodos sueltos, en el orden en que llegaron. | `titulo Text "Vacaciones"` + un `Form` | `test_un_alta_sin_root_se_envuelve_en_un_stack_y_luego_se_puede_cambiar` |
| **Gana la última línea de un id**, también en los cambios. | `-fuente` y luego `fuente Text "otra"` | `test_en_un_cambio_gana_la_ultima_linea_de_un_id` |
| **Borrar un id que no está no hace nada**, salvo dejar un aviso. | `-c_filtros` | `test_una_baja_con_espacio_vale_y_la_de_un_id_que_no_existe_no_hace_nada` |
| **Sin valla.** Una respuesta que son sólo líneas del formato se lee como un bloque (`view=pantalla`). La prosa sigue siendo texto. | el tablero sin ```` ``` ```` | `test_una_pantalla_sin_valla_se_lee_si_todo_son_lineas_del_formato` |
| **UI Lang en la valla del JSON.** Un bloque ```` ```pacai-ui ```` sin ninguna línea `{` cuyas líneas son todas nodos del catálogo o bajas se lee como UI Lang (`op` no cuenta). Una línea que no es ni lo uno ni lo otro deja el bloque como JSON, que la rechaza. | `pacai-ui view=tablero op=replace` con el tablero en UI Lang | `test_ui_lang_en_la_valla_del_json_se_lee_como_ui_lang` |
| **Vallas de tildes o de dos puntos** (`~~~`, `:::`). | `~~~pacai-ui-lang view=resumen` | `test_un_bloque_con_valla_de_tildes_o_de_dos_puntos_tambien_vale` |
| **Un `rev` del modelo** se ignora. | `view=v rev=…` | `test_la_revision_la_pone_el_motor_y_un_rev_del_modelo_se_ignora` |
| **Un `>` sin nada detrás** es un nodo sin hijos. Una lista empezada (`> a,`) sigue siendo un error. | `ahora Card "Ahora" >` | `test_un_mayor_que_sin_hijos_es_como_no_ponerlo` |
| **Ids con tildes, eñes o mayúsculas** se leen sin tildes y en minúsculas, en la línea, en los hijos y en las bajas. Dos ids que sólo cambian en eso (también contra los de la pantalla en un cambio) son un error. | `previsión_panel` → `prevision_panel` | `test_ids_con_tildes_o_mayusculas_se_leen_en_ascii_si_son_coherentes` y `test_dos_ids_que_solo_cambian_en_tildes_no_se_juntan` |

Lo que **se rechaza**, entre otras cosas (`test_una_linea_mala_se_descarta_sin_corregirla` y
`test_cambios_que_se_rechazan`):

```text
t Texto "a"                       Texto no está en el catálogo
t Text style=caption "tarde"      el posicional va justo después del componente
t Text "a" > b                    Text no admite hijos
t Text "a" query={"tipo":         JSON mal cerrado
nuevo Text "suelto"               en un cambio: no cuelga de ningún nodo
-root                             root no se borra
```

## 5. Streaming

El motor publica cada nodo en cuanto llegan él y sus ancestros hasta `root`. Así, cada publicación es un árbol
válido que sólo crece. La línea que aún está llegando se publica cerrada (`cerrar_cola` termina el texto y los
corchetes) y se sustituye al completarse
(`test_la_linea_que_aun_llega_se_publica_cerrada_y_luego_se_sustituye`).

## 6. Mediciones frente a PACAI JSON

Se usaron 52 tareas de CuyMercado (32 altas y 20 cambios), GPT-6 Luna y Claude Haiku 5.5, y cuatro
repeticiones por modelo y formato. Los dos formatos recibieron el mismo catálogo y ejemplos equivalentes.
Las peticiones se hicieron a temperatura 0, con esfuerzo bajo, sin herramientas y con una corrección disponible.

Una pantalla **válida** cumple el catálogo y las reglas del árbol. Una **exacta** cumple además la comprobación
de su tarea. Se revalidaron las [respuestas guardadas](datos/formatos-ui-tareas.jsonl) con el mismo motor.

| Métrica | PACAI UI Lang | PACAI JSON con ejemplos |
|---|---:|---:|
| Pantallas válidas al primer intento | 412/416 (99,0 %) | 407/416 (97,8 %) |
| Altas válidas al primer intento | 256/256 | 256/256 |
| Cambios válidos al primer intento | 156/160 | 151/160 |
| Pantallas exactas al primer intento | 410/416 (98,6 %) | 400/416 (96,2 %) |
| Pantallas válidas tras una corrección | 416/416 | 416/416 |
| Coste por 1000 pantallas exactas al primer intento | 0,24 US$ | 0,38 US$ |

| Modelo | Formato | Válidas al primer intento | Exactas al primer intento | Tokens de salida (mediana) |
|---|---|---:|---:|---:|
| GPT-6 Luna | UI Lang | 207/208 | 205/208 | 74 |
| GPT-6 Luna | JSON con ejemplos | 207/208 | 202/208 | 104 |
| Claude Haiku 5.5 | UI Lang | 205/208 | 205/208 | 118 |
| Claude Haiku 5.5 | JSON con ejemplos | 200/208 | 198/208 | 158,5 |

El coste de los primeros intentos incluye los tokens de entrada y salida. En esta muestra, UI Lang costó
alrededor de un 37 % menos por pantalla exacta. El cálculo usa el coste total de cada formato antes de redondear.

## 7. Cómo repetirlo

Desde la raíz del repositorio, selecciona las respuestas de los dos formatos y genera el resumen. La
revalidación usa el motor local sin llamar a los modelos. La tabla del informe separa los resultados por modelo.

```bash
directorio=$(mktemp -d)
python - "$directorio/respuestas.jsonl" <<'PYTHON'
import json
import sys
from pathlib import Path

origen = Path("docs/pacai/datos/formatos-ui-tareas.jsonl")
with origen.open() as respuestas, Path(sys.argv[1]).open("w") as seleccion:
    for linea in respuestas:
        if json.loads(linea)["brazo"] in {"lang", "json_ej"}:
            seleccion.write(linea)
PYTHON
python scripts/comparar_formatos_ui.py informe --revalidar \
  "$directorio/respuestas.jsonl" --csv "$directorio" > /dev/null
```

`resumen.csv` contiene los conteos y costes. Para el coste agregado, suma el coste de los primeros intentos de
los dos modelos (`coste_primer_intento_usd`), divide por la suma de exactas y multiplica por 1000.

## 8. Lo que no se ha probado

- Cada tarea se ejecutó por separado. El estudio no cubre conversaciones largas en la app.
- Los costes excluyen la caché de prompt.
- La comparación mide los resultados del árbol. Los tiempos de entrega parcial estimados con las respuestas
  guardadas no equivalen a una medición de streaming real.
