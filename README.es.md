<p align="center">
  <a href="README.ja.md">日本語</a> | <a href="README.zh.md">中文</a> | <a href="README.md">English</a> | <a href="README.fr.md">Français</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.it.md">Italiano</a> | <a href="README.pt-BR.md">Português (BR)</a>
</p>

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/brand/main/logos/facet/readme.png" alt="facet" width="400">
</p>

<p align="center">
  <a href="https://github.com/mcp-tool-shop-org/facet/actions/workflows/ci.yml"><img src="https://github.com/mcp-tool-shop-org/facet/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT License"></a>
  <a href="docs/experiments/"><img src="https://img.shields.io/badge/record-spec%20%E2%86%92%20report%20%E2%86%92%20ruling-8a6f3f" alt="The record"></a>
  <a href="https://mcp-tool-shop-org.github.io/facet/"><img src="https://img.shields.io/badge/landing%20page-live-2ea043" alt="Landing page"></a>
  <a href="https://m8ven.ai/mcp/mcp-tool-shop-org/facet?s=readme"><img src="https://m8ven.ai/badge/mcp/mcp-tool-shop-org/facet" alt="M8ven Score"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/mcp-tool-shop-org/facet"><img src="https://api.scorecard.dev/projects/github.com/mcp-tool-shop-org/facet/badge" alt="OpenSSF Scorecard"></a>
  <a href="https://www.bestpractices.dev/projects/17748"><img src="https://www.bestpractices.dev/projects/17748/badge" alt="OpenSSF Best Practices"></a>
</p>

<p align="center">
  <strong>A styled 2D concept goes in. A textured 3D asset comes out.</strong><br>
  Local-first — your own GPU, with a metered cloud step where it will not fit<br>
  No non-commercial licence anywhere in the chain
</p>

---

[Observe cómo se reproduce el movimiento de un personaje reconstruido, tanto al caminar como al correr](https://mcp-tool-shop-org.github.io/facet/#crossing) · [Examina el proceso de transferencia del modelo](https://mcp-tool-shop-org.github.io/facet/handbook/crossing/)

El estilo se aplica **al activo**, en el espacio de la textura, y no se pinta por vista ni se une posteriormente. Si se le proporciona a la herramienta una forma exagerada en 3D, devolverá una malla texturizada cuyo color proviene de una referencia estilizada de *esa* malla, y todo lo que la referencia no pueda ver se rellenará con un pincel de retoque con máscara y una dilatación consciente de la superficie.

Recibe su nombre de las dos partes del problema: los polígonos y la cara que deben mantener.

## Instalar

La herramienta en sí es un conjunto de scripts locales que se ejecutan en las rutas que se especifican; clone el repositorio y lea [cómo empezar](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/).

**Dos servidores MCP y una CLI se distribuyen como paquetes**: el índice de registros, para que un asistente pueda consultar el historial de pruebas en lugar de leerlo, y el servidor de medición 3D (añadido en v0.4.0 y unificado en Python 3.11–3.14 en v0.9.0), de modo que dos activos medidos con meses de diferencia pasen por un único camino de código con hash de procedencia.

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
pip install "facet-mcp[face]"          # direct LiteRT 478-pt FaceMesh V2, Tier 1-3 FACS & JALI FACE_PMBANK_v1
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*Nota para Linux sin interfaz gráfica (Debian/Ubuntu):* `open3d 0.20.0` vincula las bibliotecas compartidas en tiempo de ejecución que no están preinstaladas en los contenedores mínimos; ejecute `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1` antes de `facet-measure`.

Añada ambos servidores stdio a la configuración de su cliente MCP (`claude_desktop_config.json`, `.mcp.json` o la configuración del IDE):

```json
{
  "mcpServers": {
    "facet-record": {
      "command": "npx",
      "args": ["-y", "@mcptoolshop/facet"],
      "env": { "FACET_INDEX_DB": "/path/to/facet/docs/index/facet.db" }
    },
    "facet-measure": {
      "command": "facet-measure"
    }
  }
}
```

`facet-mcp` es el servidor MCP stdio que opera sobre el registro (seis herramientas, con la verificación de cuatro puntos como una superficie de salud que rechaza), `facet-index` es la CLI de ejecución única (`build` / `verify` / `q` / `claims`), y `facet-measure` (registrado como un script de consola en v0.9.0) es el servidor MCP stdio que opera sobre los ocho comparadores numéricos de malla y textura en 3D. Ejecute `facet-mcp` o `facet-index` desde dentro de un directorio de trabajo, o pase `--db` / `$FACET_INDEX_DB`.

### `facet-mcp`: 6 herramientas MCP de registro de decisiones

Cada parámetro lleva un esquema JSON explícito `description` (`T103`) y cada herramienta declara 4 indicaciones `ToolAnnotations`:

| Herramienta | Parámetros | Mutabilidad y comportamiento |
|---|---|---|
| `record_health` | *(ninguno)* | Solo lectura. Devuelve el estado de salud del certificado (`SERVING`, `SERVING_STALE` o `REFUSING`), el estado de cada uno de los cuatro puntos y la diferencia de antigüedad del corpus. |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | Solo lectura. Búsqueda clasificada BM25 SQLite FTS5 en `"all"` o en una de `"experiments"`, `"rulings"`, `"handoffs"`, `"claims"`, `"laws"`, `"phenomena"`, `"profile_decisions"`, `"artifacts"`. Rechaza si no está verificado. |
| `record_get` | `table: str`, `key: str` | Solo lectura. Búsqueda de un único elemento indexado por clave principal o `id` devuelto desde `record_query`. |
| `record_claims` | *(ninguno)* | Solo lectura. Analiza las afirmaciones de estado actual en los documentos gobernados en comparación con la verdad fundamental indexada. |
| `record_verify` | *(ninguno)* | Escritura idempotente en un archivo secundario (`<db>.cert.json`). Ejecuta las cuatro pruebas de verificación (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`). |
| `record_build` | *(ninguno)* | Reconstrucción idempotente de la base de datos derivada (`docs/index/facet.db` + `<db>.cert.json`) a partir del corpus en formato Markdown, seguida inmediatamente de la verificación de cuatro puntos. |

### `facet-measure`: 8 herramientas MCP de medición numérica en 3D (actualizadas en v0.9.0)

`facet-measure` responde a la **mitad numérica** de una comparación y nunca indica si la salida es buena. Cada carga útil lleva la versión del servidor, el hash del archivo del instrumento y un hash de configuración, y `measure_report` **rechaza** la comparación si hay una discrepancia, que es la propiedad para la que existe todo esto.

Verificado ejecutando un **verbo** en lugar de `--help`: una malla de control devuelve 786.432 caras con una envolvente de identidad completa en una máquina que no tiene ningún directorio de trabajo.

| su Python | `pip install "facet-mcp[measure-full]"` le proporciona |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **las ocho herramientas**: `open3d>=0.20.0` instala las ruedas oficiales `cp310–cp314` desde PyPI |
| **3.15+** (o `facet-mcp[measure]`) | cuatro herramientas ligeras (`mesh_stats`, `mesh_topology`, `anchor_check`, `measure_report`); las cuatro herramientas de trazado de rayos/UV Open3D devuelven **`4` RECHAZADO** y especifican `open3d` |

*⚑ Actualizado en el lugar en v0.9.0 (19 de diciembre de 2026): a través de v0.8.3, `open3d 0.19.0` solo publicó las ruedas `cp38–cp312` en PyPI, por lo que Python 3.13 por defecto utilizaba 4 de las 8 herramientas a menos que se instalara manualmente una URL de rueda Open3D `main-devel` ([E31](docs/experiments/E31-ruling.md)).
Ahora, la versión superior `open3d 0.20.0` incluye ruedas `cp310–cp314` en PyPI, lo que desplaza el marcador a `python_version < '3.15'`. Tenga en cuenta que la envolvente de identidad sigue registrando el hash del archivo del instrumento en lugar de las versiones de las bibliotecas de terceros.*

| Herramienta | Nivel adicional | Parámetros | Instrumento y medición combinados |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py`: recuento de vértices/caras, áreas de silueta ortogonal, proporción de polígonos de la banda de la cabeza, curvatura de la superficie. |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py`: componentes conectados, aristas de límite/no-manifiesto, estanqueidad, característica de Euler. |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py`: comprobación de equivalencia de bytes, píxeles, matrices `.npy` o JSON entre archivos o directorios de estado. |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | Diferencia de carga útil protegida por hash en proceso (`left` + `right`, sin dependencias externas) o comparación PNG `verify/gate1_sheet.py` (`sheet`). |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — Open3D: límite superior del rango de trazado de rayos para los texeles UV válidos que puede alcanzar un anillo de cámara. |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py`: percentiles del grosor de los rayos de vista frontal/trasera para `--thin-extent`. |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py`: proporción de pintura de la etapa 1 proyectada que incide en texeles UV no válidos o fuera de la superficie. |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py`: proporciones de atribución de texeles válidos `reference` / `brush` / `dilation` (+ desglose por componente). |

*A través de v0.3.1, la rueda contenía dos archivos `.py` y ninguno de los instrumentos de medición, por lo que un servidor de medición instalado no tenía nada que ejecutar. Nadie se dio cuenta durante cuatro versiones porque este repositorio ES el directorio de trabajo: la herramienta funcionaba donde se compilaba y nunca había estado en otro lugar.*

⚠ **`pip install facet-mcp` estaba roto en todas las versiones publicadas hasta v0.3.0 y se ha corregido en v0.3.1.** La rueda instala `facet_index` como un módulo de nivel superior, por lo que hasta e incluyendo v0.3.0, resolvía la ubicación del registro en relación con `<venv>/Lib`, que no contiene ni el corpus ni el índice, y `build`, `claims` y `q` sin `--db` fallaban.
**En v0.3.0 o anterior, utilice el binario `npx` anterior.**

A partir de v0.3.1, la raíz se resuelve **probando el registro** en lugar de asumir que existe: ejecute cualquiera de los comandos desde dentro de un directorio de trabajo y lo encontrará; ejecútelo desde cualquier otro lugar y saldrá con el mensaje **`4` RECHAZADO**, indicando ambos directorios que intentó y ambos marcadores que buscó.
`$FACET_INDEX_DB` ahora es leído por ambos comandos y selecciona qué *índice*, nunca qué *corpus*. Medido en una rueda compilada a partir de `main` e instalada en un entorno virtual limpio: [E24](docs/experiments/E24-ruling.md).

*Este bloque se ha corregido dos veces. Inicialmente decía `pipx install facet-mcp # or the Python package directly`, hasta que la verificación de v0.3.0 ejecutó un **verbo** en lugar de `--help`.
Luego, indicó que la rueda "solo funciona para `q` y `claims`" — **`claims` tampoco funcionaba**, lo que E24 descubrió al probarla. Ambas correcciones se encuentran en
[known-defects.md](docs/known-defects.md) junto con sus mediciones.*

## Estado actual

**Cuatro activos aceptados, de cuatro clases de objetos diferentes, sin costo alguno.** Cada uno fue aprobado
por el Director en su propia configuración — en el GLB o en hojas de tamaño completo — y no mediante un criterio
que estableciera un umbral.

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| objeto | clase | aceptado | referencia / pincel / dilatación |
|---|---|---|---|
| **Character (W3)** | humanoide | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | vehículo, estructura delgada | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | bestia, membranas de las alas | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | accesorio, near-2D, gris sobre gris | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

Los datos corresponden a texels válidos, y **no son comparables entre diferentes objetos**; un barco
oculta la mayor parte de sí mismo desde la altura de los ojos, y un animal oculta la mitad. Analice cada uno en relación con su propio
límite de alcance predefinido, en el que alcanzan el **86–93%**: la diferencia entre
las filas es la geometría, no la regresión. [Números completos, con sus denominadores](docs/handbook/subjects.md).

**Un quinto objeto está en proceso, y es la primera referencia construida desde el principio
(2026-08-17 → 2026-08-19).** A1, "el archivista", comenzó a partir de una referencia que contenía su
propia receta integrada, en lugar de un concepto de arcilla, y cada etapa posterior se ha basado en
eso: el canon se ratificó en **16/16 superficies** antes de que existiera una malla, una malla aprobada por
el Director, un entorno que reprodujo la referencia **pixel a pixel tres veces**, un
conjunto de ocho vistas aceptado con un manifiesto sha256, y dos fallos de contaminación
identificados, cada uno medido en un mecanismo antes de realizar cualquier cambio. El proceso de renderizado se aprobó
[2026-08-19](docs/experiments/E70-baked-look-report.md) — **en cuanto a la identidad y el conjunto de prendas, y ese es el alcance total de esa aprobación.**

**Luego, el pincel se abrió y solo dibuja en los huecos.** El primer trazo se realizó con una desviación de 90 grados el
2026-08-19: la invariancia ANDON mostró **0,014 lv con el componente caliente más grande de 0 px**
fuera de la figura en 472.318 px probados, y `commit` dibujó **3.585 texels**, rellenando los huecos
**2.044.423 → 2.040.838** con el atlas de origen verificado byte a byte después. En
la vista del Director, el triángulo pálido en el cuello del chaleco se volvió de color ciruela y la costura
se ve como una sola prenda. No creó una cara, no giró la cabeza ni pintó un segundo chaleco.

**El resultado metodológico es más importante que el activo.** A lo largo de todo ese proceso, la
intensidad de ControlNet nunca se modificó; cada corrección **eliminó una causa** en lugar de aplicar
fuerza contra ella. Dos de los fallos fueron defectos de especificación del propio asesor, detectados por
los sistemas de ejecución y por un canal de revisión externo antes de que se gastara un crédito, y ambos se mencionan
en el registro junto con la medición que los invalidó.

**Es una cadena de procesamiento, no un generador de un solo personaje.** Contradezca la especificación en
ocho elementos identificados y el resultado será **8/8**; la mediana ΔE es de 46,3 frente a 6,2 en cinco
controles mantenidos, mientras que la figura permanece siendo el mismo personaje. La estructura se mantiene mediante la malla y
el control; los atributos identificados se ajustan al resultado.

**La cuestión del proyector se cerró el 2026-08-16** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)).
Las ocho placas **se componen**: se reconstruyen a partir del conjunto por vista, utilizando
pesos de borde × orientación × visibilidad; el atlas renderizado superó el umbral de aceptación del Director por primera vez en esta ruta — dos veces, en dos procesos — junto a
un atlas enviado cuya ruta había estado destruyendo la pintura; las placas están de acuerdo. La cadena que lo logró se encuentra en `tools/`
(`emit_view_aovs`, `s3_composite`, `flow_estimate`, `s3_run`, `s3_sheet`,
`atlas_from_aovs`, `twin_mesh_warp`), construida en gran medida a través de un canal de revisión externo
cuyas afirmaciones de calibración nominadas se han mantenido **veinte de veinte**, cada una
verificada aquí al ejecutarla antes de confiar en la compilación.

**El canon son datos y establece los límites del gasto (2026-08-17).** La especificación de identidad
nombró diecisiete elementos; el flujo de trabajo que generó los gemelos nombró dieciséis; la configuración predeterminada, una ejecución nueva, nombró seis. Nada los conectaba, por lo que cuatro procesos
repararon la composición aguas abajo de la pintura que era incorrecta en la fuente. El canon es ahora una
base de datos con clave en **superficie**: una lista de elementos no puede mostrarle lo que falta, y un
campo ocupante anulable convierte un hueco en una fila, y `canon_gate` se ejecuta **dentro** de las herramientas que
crean una generación, antes de que exista el directorio de salida. Se rechaza una generación cuyo resultado no
cubre el canon ratificado y no se escribe nada.

**Es un enrutador y está configurado para fallar de forma segura.** Resuelve un objeto en su archivo de canon, cubre
un resultado en **ambas** direcciones y lleva un alcance. **Una herramienta que crea un resultado y a la que no se le proporciona un canon no procede de forma silenciosa; lo rechaza.** La vía de escape para un objeto que genuinamente no tiene ninguno está respaldada por un censo y no puede ser utilizada por un objeto que sí lo tiene:
`--no-canon --subject GALLEON` procede y se anuncia; `--no-canon --subject W3` se
**rechaza**, porque W3 tiene superficies. Esto cierra la casilla de verificación por construcción, no por convención, y es importante porque la forma anterior — `if args.canon:` — permitió que
el controlador enviado PowerShell pasara silenciosamente por la puerta.

**La segunda dirección es la que detecta un defecto real.** Comprobar que el resultado *contiene* el canon encuentra un resultado escaso. Comprobar que todo en el resultado *es* canon
encuentra una frase que nombra algo que el personaje no tiene, y había una en
el valor predeterminado activo: **`gold necklace`**, que este repositorio ya había medido como un nombre incorrecto
del medallón dorado, *"y el elemento sobrevive por accidente."* Un resultado que cubra con esa frase añadida ahora devuelve `missing: 0` y se rechaza de todos modos, nombrando la cláusula.

```
canon_gate 1.0.0  census  (occupancy is not ratification)
subject      named   occupancy   ratified   prof_hit surfaces
W3              19       24/24      24/24       5/19 canon/w3.surfaces.json
GALLEON         13           -          -      11/13 NONE
DRAGON          11           -          -      10/11 NONE
LONGSWORD        5         5/5        5/5        4/5 canon/longsword.surfaces.json
E10-LAYER        1           -          -          - NONE
LOGO             0           -          -          - NONE
A1              10       16/16      16/16      10/10 canon/a1.surfaces.json
```

`prof_hit 5/19` es un **ejemplar que se dejó deliberadamente roto**: es el valor predeterminado activo que realmente utilizaría una ejecución, por lo que se supone que el primer `--profile character.json` debe detenerse. Reparar
la cadena eliminaría la evidencia.

**Y hay una hoja de trabajo, porque los cuatro objetos que no tienen un canon establecido no van a moverse por sí solos.** Emite cada superficie, implicando el *tipo* de objeto; por lo tanto, un agujero es una fila antes de que alguien le haya dado un nombre, y se convierte en una IDENTIDAD.md, transformándola en un inventario, uniendo las partes en pares para confirmar, y reservando espacios para cada vista. Es **estructuralmente incapaz de ocupar un espacio**, y esa es la propiedad que se pone a prueba: una frase que actúa como veneno y que llega con una superficie ya asignada no se escribe. Generar un canon es como una persona que sigue una referencia; la hoja de trabajo simplemente hace que el proceso sea más económico y completo.

**El límite de la puerta se establece explícitamente, en lugar de dejarse a la interpretación.** Comprueba las frases del canon ratificado en ambas direcciones, dentro de un alcance. **No** comprueba paráfrasis ni sinónimos; la correspondencia semántica colocaría un modelo dentro de una puerta, lo cual este repositorio rechaza por principio, ni comprueba los elementos por vista hasta que se declare un alcance de vista, ni si un material nombrado se encuentra en la *superficie* correcta. Los espacios de alcance existen y sus listas de superficies están vacías: llenarlos es un proceso manual, al igual que llenar los espacios. Cuatro objetos tienen un archivo IDENTITY.md y no tienen un archivo JSON de superficies; se dejaron sin completar en lugar de generarse sin seguir la referencia.

**Se mide cuántos elementos puede contener una instrucción, y no alcanza el canon.** La literatura establece el precio de cada elemento adicional de la instrucción, lo que afecta a si los elementos aparecen o no, en un rango mucho menor al nuestro, por lo que una solicitud de Opus preguntó si las imágenes ya pagadas podrían resolverlo. **No pueden, y la razón es estructural:** ningún elemento del corpus mantiene su frase constante mientras que la cantidad que lo rodea varía *y* puede estar ausente. Lo que sí proporcionan es un límite unilateral, desde cinco instrucciones en una cámara con un control, una máscara y una semilla idénticos; en una escala de elementos de **10 → 17**, se elimina cualquier elemento que estuviera presente en 10, mientras que un cambio de identidad en *cero* elementos modificó todo el intervalo de calibración. **El canon de W3 solicita 19, y el corpus nunca lo alcanza** ([E55](docs/experiments/E55-density-vs-identity-report.md)). El estudio imprime los tres números que se combinan: 24 superficies de instrucción, 25 comprobaciones requeridas, 19 elementos únicos; por lo tanto, nunca se cita una cantidad de cobertura en relación con una medición de la cantidad de elementos.

**Un sexto objeto se utilizó para responder a una pregunta diferente y devolvió un resultado negativo (2026-09-22).** Se reconstruyó un guardián del puerto para `ai-rpg-stage` para probar qué sucede *después* de la pintura (poses y accesorios), y se reconstruye correctamente y luego **falla en el auto-rigging**. Cuatro posibles causas fueron eliminadas mediante la medición, en lugar de mediante la argumentación: entrada sin texturas, cantidad de componentes, topología de la malla y la pose. **El discriminador no se ha identificado**, y [`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) contiene la tabla de lo que se probó, sin indicar una causa, porque la única causa que este repositorio identificó, la separación del brazo al torso, fue refutada en la misma hora por una pose A real que falló en una *separación* mayor que una pose que tuvo éxito.

**Lo que resultó de esto es un contrato de tamaño y dos puertas.** Cada reconstrucción que realiza esta ruta se normaliza a **1.002 en su eje más largo**, medida en cuatro activos no relacionados, con tres decimales; por lo tanto, una malla de accesorio no tiene una escala real y un escudo de calefacción cargado tal cual es una puerta de 1.8 m. El tamaño real de un accesorio ahora se declara una sola vez en milímetros, se almacena junto al archivo y se comprueba en lugar de confiar en él (`tools/prop_scale.py`, unidad de escena **1.0 = 1.8 m**). Un accesorio que *toca* una figura en un vértice no se mantiene, por lo que la puerta de contacto informa una distancia mínima **y un área de contacto** (`tools/verify/prop_contact.py`); el activo que lo provocó tocó en 0.00072 en 97 puntos de 624.510 y claramente no estaba siendo sujetado. Y el resultado de un auto-rig ahora se lee en lugar de asumirse: `tools/verify/rig_report.py` enumera las articulaciones, compara la malla como un *conjunto* en lugar de una cantidad y dice si hay o no un "skinning".

**Una mano con seis dedos alcanzó una hoja aceptada después de pasar por cuatro puertas que no podían ver las manos.** El director lo encontró simplemente observando. La cláusula 7 del canon (cinco dedos por mano) existe porque la cláusula 2 la causó, y ahora las manos son un elemento de aceptación en su zoom, en lugar de algo sobre lo que las métricas guardaban silencio.

## La ruta

```
  styled 2D concept ╌╌► clay prep ╌╌╮   ← CANDIDATE hop, walked once. Not a route
                                    ╎     stage. Everything below it is the route.
                                    ▼
form-exaggerated clay concept ──► image-to-3D ──► weld ──► density allocation
                                                             │
                    cull what no camera can see ◄────────────┘
                                 │
                                 ▼
       twins, generated from THIS mesh ──► project ──► brush the holes ──► fill
```

Paso a paso, con la justificación de cada uno: **[el manual](docs/handbook/index.md)**.

**El salto discontinuo es nuevo y se ha diseñado deliberadamente para que no sea sólido.** La primera caja de la ruta siempre ha mostrado *concepto de arcilla*, y hasta ahora nada aquí lo había generado; cada arcilla llegaba a mano y se procesaba en el camino. Ahora existe una herramienta de concepto a arcilla y su primer par se ha probado a tamaño completo: pose, muñequeras, medallón del cinturón y dobladillo rasgado; la masa de la melena no; la fuga de color se midió en toda la imagen con **C\* p99.9 = 13.15** con un fondo acromático uniforme. **Lo que este par no puede mostrar es si la malla vuelve mejor**, que es la única pregunta que lo promueve, por lo que sigue siendo un candidato con su evidencia registrada: **[preparación del concepto](docs/concept-prep.md)**.

## Lo que lo hace funcionar

Seis hallazgos, cada uno de los cuales requiere un experimento y cada uno de los cuales se generaliza más allá del objeto que lo produjo. [La versión completa, con las mediciones](docs/findings.md).

- **Primero la forma, luego el estilo.** Los reconstructores interpretan el ruido superficial como geometría. Una arcilla limpia, similar a una escultura, con planos deliberadamente exagerados, produce una mejor topología que un sprite estilizado; el gemelo estilizado se genera simultáneamente y se convierte en la referencia de color.
- **Define el rostro, obtén un rostro.** Un recorte de busto coloca entre un **3,1 y un 4,5 veces** más polígonos en la cabeza, y la diferencia es estructural: párpados separados, un pliegue en la frente, cavidades nasales modeladas, no un desenfoque más marcado.
- **Los gemelos pertenecen a una malla, no a un personaje.** Reutiliza un gemelo en diferentes mallas y la cobertura se reduce del **62% al 22,7%**, porque los brazos se proyectan en el espacio vacío junto al modelo. Genera gemelos a partir de la malla que vas a texturizar, cada vez.
- **La identidad pertenece a la instrucción.** Un elemento canónico que no se menciona en la instrucción aparece por accidente y desaparecerá de la misma manera; se mide cuando las placas doradas para las rodillas resultaron estar presentes en la imagen solo a través del ruido en un ControlNet defectuoso.
- **Consulta la geometría, no un umbral.** Reemplazar una máscara basada en claves con la silueta exacta del trazado de rayos movió la cobertura de referencia del **28,4% al 39,1%** de texeles válidos: estrictamente aditivo, sin difusión, sin GPU. El ajuste de claves basado en la mediana de las esquinas ha fallado **cuatro** veces aquí y se ha retirado: un degradado pintado, un renderizado de arcilla en tonos grises, el fondo de estudio iluminado de un modelo de difusión y una referencia de difusión cuyas propias esquinas abarcan L\* 48,1–81,1. ⚠ La forma aún se incluye en un producto, `tools/verify/gate_mesh.py`, que muestrea una sola esquina: se indica aquí en lugar de aplicarse de forma silenciosa.
- **Elimina lo que ninguna cámara puede ver, del atlas y nunca de la malla.** El 49% de los texeles del atlas son invisibles desde el exterior; excluir esas caras reduce la interpolación en un **68%**. Excluir en lugar de eliminar hace que el fallo sea imposible en lugar de simplemente detectable.

## Qué no está resuelto

Nombrado y medido, en la página principal en lugar de en una nota al pie. [Todos ellos, ubicados en el código](docs/known-defects.md).

- **Algunos mapas de superficie visibles se asignan al espacio del atlas, pero ninguna operación de horneado los modifica**, y se representan como el negro predeterminado sin modificar de la imagen. El motor de horneado de Blender utiliza un muestreo centrado en texeles, por lo que un triángulo que no se superpone a ningún centro de texel queda vacío; sus propios desarrolladores
[denominaron el mecanismo e implementaron una solución](https://projects.blender.org/blender/blender/pulls/161752)
dos semanas después de la versión en la que se midieron todos los valores aquí. Es una propiedad de la ruta,
no de un objeto específico: medido en un activo, **no medido en los otros cuatro**.
- **La banda de los bordes ocupa el 0,00% de la referencia de la etapa 1** en las ocho cámaras; el acero sobre un fondo gris se sitúa exactamente en el umbral del objeto. La unión recupera el 55,72%.
- **Los bordes de los trazos no se nivelan de forma predeterminada (se agregó la opción `--seam-sigma` en v0.9.0).** En
las ejecuciones históricas registradas, un límite de procedencia presenta una variación de textura
**5,5 veces** mayor que la variación de textura normal; la región que el Director nombró presenta una variación de
**9,5 veces** mayor. ⚑ **Actualizado en v0.9.0:**
`texpass_iter.py commit --seam-sigma <float>` ahora proporciona una regularización por isla y una
nivelación de desplazamiento tonal gaussiana de Shepard en los texeles recién agregados (manteniendo
`0.000000` delta en los texeles ya estilizados y reduciendo los bordes sintéticos en `>75%`
en `T105`, mientras que `selftest` ahora se ejecuta en un directorio temporal aislado para que los árboles `--state`
sigan siendo idénticos en bytes en `T104`); las versiones predeterminadas permanecen sin nivelar para la compatibilidad con las ejecuciones históricas hasta que se determine en una hoja de pruebas.
- **La dilatación predeterminada del atlas se extiende entre islas no relacionadas (`--island-bounded` y
`--surface-aware` disponibles).** Con la dilatación predeterminada anterior, el 74,9% de los texeles dilatados
obtienen su color de otra isla, con una mediana de 0,177 de distancia en una figura de 1,0 de altura. ⚠
**Esta proporción se refiere a los texeles del atlas y no es una afirmación sobre lo que ve una cámara**: la dilatación
representa el 26,95% del atlas generado y el **4,95% de los píxeles de la figura renderizada**, una proporción de 0,18.
Los elementos de pintura se encuentran en gráficos grandes, los agujeros en gráficos pequeños, por lo que un texel dilatado es económico en el espacio de la pantalla. ⚑ **Actualizado en v0.9.0:** `texpass_finalize.py --island-bounded` restringe la dilatación del atlas de la fase 1
estrictamente a `valid & ~grown` sin repetición antes de la dilatación de 16 pasos en el borde (eliminando la extensión cruzada en `T105` junto con el relleno de vecinos más cercanos en 3D en `--surface-aware`).
- **⚑ El defecto que determina la aceptación se debe a la PINTURA, no a ningún relleno**; regiones
que muestran el color de otro material, que ninguna estadística de mote puede detectar. Medido de tres maneras por
tres sesiones en tres espacios: **91,05% `reference`, con un enriquecimiento de 0,99**, exactamente
en la tasa base; la misma clase en verde tela **68,46% `reference`**; y en una hoja delgada, los
propios texeles pintados de la superficie **18,77%** contaminados frente al **5,55%** del relleno de dilatación.
El relleno se obtiene correctamente del vecino pintado más cercano, y ese vecino ya es incorrecto. La mezcla en sí es una división de dos bandas no documentada
(`M + gaussian_blur_σ16(B − M)`) que mide **el peor de cuatro** valores alternativos en los mismos
puntos.
- **⚑ Una superficie pintada resulta con bandas, y es el hallazgo de propiedad anterior que se aplica a
un objeto aceptado.** La superficie gemela de A1 es un lavado continuo; el horneado se divide en
bandas verticales de diferentes tonos de melocotón. `project_twins` es **el ganador se lo lleva todo**: una cámara gana cada
texel de forma definitiva según el peso de la cara, la propiedad en lugar del promedio, y la superficie se ve por
la vista frontal y los dos cuartos de 45°, que **no coinciden en el valor del color en R 13,0 / G 13,9
/ B 18,3** en el anillo aceptado. Donde dos gráficos UV en la superficie pertenecen
a diferentes cámaras, la diferencia se manifiesta como un paso marcado, por lo que **las bandas son límites de isla, no suciedad** y tampoco la clase de agujero gris. **El pincel estructuralmente no puede corregirlo**: `commit` escribe solo en los texeles de agujero y los texeles estilizados están congelados. Se nombran dos soluciones y ninguna se aplica: dejar que la vista frontal posea toda la banda de la cabeza, o una mezcla de bordes
**que permita reescribir la piel estilizada**, lo cual ninguna etapa de esta ruta puede hacer actualmente.
El promedio ponderado ya se acumula en la herramienta y el atlas mezclado ya existe
en el disco; nadie lo ha puesto delante del Director. **Esto estaba presente en la hoja de la que se aprobó el horneado**, y la aprobación cubría la identidad y el conjunto de prendas; un defecto abierto en un artefacto aceptado no es una contradicción, pero el registro no debe indicar que la aprobación cubre una propiedad que nadie calificó.
- **Las vistas nunca son independientes, lo que limita cada corrección de mezcla.** Para cada grupo de defectos,
**el 100% de las superficies con dos o más cámaras contribuyentes tienen todas dentro de un rango de 90°**
(mediana de 45°), y el 21% de las superficies con defectos son vistas por una sola cámara. Las vistas adyacentes bajo
un control casi idéntico fallan juntas, por lo que las ganancias publicadas de fotogrametría de múltiples vistas no
se transfieren aquí en su totalidad.
- **Cada reconstrucción en esta ruta es una carcasa hueca de doble pared**, con paredes de aproximadamente dos
voxeles. Ningún predicado volumétrico es válido en una de ellas.
- **Las placas no coinciden en los límites de materiales no especificados, y el canon es la clave**
(16 de agosto de 2026). La deformación interior de la malla a la superficie gemela medida
**3,5–11,1 px de mediana** en todas las ocho vistas en comparación con las medianas de la silueta de 1,2–3,0; cada región que el Director
circuló (corte de la manga, mano, parte superior del botín) es una unión de materiales que el mensaje
nunca nombró. ⚠ **CORREGIDO el 17 de agosto de 2026, y la corrección agudiza el hallazgo.**
Esto decía: "el mensaje registrado contiene seis elementos"; medido, esto une dos archivos diferentes. El flujo de trabajo que generó las superficies gemelas nombra
**16/17**, faltando solo el agarre; el *perfil de pincel predeterminado* nombra seis. Ambos son verdaderos, y la oración hizo una
afirmación falsa de ellos. Lo que se mantiene y es más importante: el agarre, el brazalete, la espinillera y la mano
aparecen **cero** veces en el mensaje de 16 frases, porque **no existe ningún elemento para ellos en
el canon**. Un mensaje completo aún no puede nombrar una mano que nunca se especificó.
✅ **CERRADO el 17 de agosto de 2026**: se recorre la lista de superficies, se completa y se **ratifica 24/24**, y
la puerta ahora rechaza un mensaje que no la cubre.
- **El 4,65–5,57% de los texeles válidos son superficies que ninguna cámara de anillo plano puede ver**; fallan
en la puerta de profundidad en todas las vistas, ninguna ruta de proyección puede pintarlos y la canalización enviada los cubrió con la inundación ciega a las islas que creó las marcas oscuras. Necesitan una política (material neutro, pincel o aceptación), no una corrección
([informe E49](docs/experiments/E49-finish-and-cap-report.md)).
- **Polígonos de color plano en las hojas de grado aceptado**: la única clase abierta del Director.
⚠ **La hipótesis del pase de relleno es FALSA (17 de agosto de 2026).** El relleno huérfano mide *por debajo*
de su propia tasa base en el defecto (0,27), los parches se encuentran en el 90–99% de los texeles pintados normales, y el mismo defecto está presente en un renderizado creado a partir de un atlas que
predata la reparación que se le atribuyó. En cambio, se rastrea hasta su origen: la superficie gemela de la vista de renderizado está limpia allí, y una
**vista diferente** posee 97/115 píxeles de defecto en una orientación de 0,68 frente a 0,60. El parche angular es un
**artefacto de dispersión** y el color es una diferencia real entre vistas en una superficie que ya está nombrada, por lo que una regeneración de la superficie gemela no está justificada por "el defecto está en las superficies gemelas".
⚠ **Y la reparación que esta página propuso también es FALSA (17 de agosto de 2026).** Decía: *"un
compositor que prefiera la vista de destino es la corrección de alcance y no cuesta nada".* El
compositor ya existía y ya era el predeterminado; medido en comparación con el clasificador plano en las imágenes fijas de una ejecución registrada, el primer destino
**aumenta** el recuento en el destino nombrado (38 → 40) y lo aumenta bruscamente en otros dos (23 → 64, 36 → 110), volviéndose
*más* conectado al hacerlo. El mecanismo: **la forma es la propiedad, el color no lo es.**
El color oliva es la propia pintura de la vista 6 de una superficie que la vista 6 está pintando correctamente, por lo que en el destino 6, donde el primer destino significa *preferir la vista 6*, la política maximiza exactamente la pintura de la que está hecho el defecto. **Una política de propiedad no puede corregir una diferencia de color entre vistas en una superficie correctamente atribuida**, lo que retira la familia en lugar de solo un brazo ([E52](docs/experiments/E52-target-first-flats-ruling.md)). Lo que queda es una pregunta de pintura y cuesta una generación. *Texto obsoleto, conservado según la regla de correcciones: "islas huérfanas del tamaño de triángulos individuales, rellenas de forma plana a partir de muestras gemelas adyacentes a los bordes tomadas con la silueta no erosionada".*

- **Una reconstrucción que no aplicará un rigging automático, sin ningún discriminador conocido.** Uno de los seis sujetos se reconstruye correctamente y falla en el rigging automático. Entrada sin texturas, recuento de componentes, topología de la malla y la pose se eliminan mediante mediciones, y la causa por la que este repositorio *sí* nombró algo se falsificó en la misma hora, por lo que la tabla se mantiene sin ella. Asignar un rigging que sí existe tiene un límite medido en lugar de una solución: aproximadamente 20 grados de rotación del brazo se mantienen correctamente, aproximadamente 110 grados dañan los hombros y la unión rígida de la placa [no lo repara](docs/tools.md); las tres reparaciones intentadas se midieron y las tres fallaron.
- **Ningún accesorio ha sido montado y aceptado.** El contrato de tamaño y la puerta de contacto existen y se prueban con mallas sintéticas a una separación conocida. Aún no se ha colocado nada en una mano y se ha evaluado en el zoom del director, y hasta que eso suceda, la puerta es un instrumento sin base en un activo real.

## Cómo se ejecuta este repositorio

La disciplina es tan importante como el producto y el proceso, y existe por una razón: una iteración anterior realizó diez sesiones en las que cada una evaluó su propio resultado y escribió conclusiones que la sesión siguiente leyó como un hecho establecido. Nada de ese proceso era verificable.

- **Especificación antes del trabajo, informe después, decisión final**, y la sesión que diseña un experimento nunca califica sus propios resultados. Setenta y nueve experimentos están en [el registro](docs/experiments/).
- **Las correcciones se aplican en su lugar, junto a la medición que las refutó**, nunca como eliminaciones discretas. Seis afirmaciones heredadas se falsificaron en la sesión fundacional, y las seis siguen siendo legibles junto a lo que las reemplazó.
- **Los fallos permanecen en el repositorio con su razón.** [`tools/superseded/`](docs/tools.md) no es un archivo; cualquiera puede ejecutar esas herramientas y observar cómo fallan de la misma manera.
- **Un resultado negativo es un éxito total**, que se informa y se cierra en lugar de ajustarse a un número.
- **Las pruebas se ejecutan en el commit que modifica el código**, con 1641 pruebas recopiladas en dos niveles, con CI con restricciones de ruta en las 1584 pruebas herméticas.
- **El registro se puede consultar.** Un índice SQLite + FTS5 sobre todo el proceso, verificado en cuatro etapas. Encontró un recuento de decisiones que el texto tenía incorrecto en tres sitios, contando el propio registro.

## Dónde está todo

| Documento | Qué cubre |
|---|---|
| **[El manual](docs/handbook/index.md)** | la guía: la ruta paso a paso, los sujetos, el sistema de perfiles |
| **[Accesorios y riggings](docs/handbook/props-and-rigs.md)** | la etapa posterior al pintado: el sujeto que no aplicará un rigging automático y los dos contratos que convierten un accesorio en un accesorio |
| **[Preparación del concepto](docs/concept-prep.md)** | el salto de arcilla candidato: su recorrido de la Puerta 0, su colocación y el elemento de licencia que abre |
| **[El registro](docs/experiments/)** | setenta y nueve experimentos: especificación, informe, decisión y cada predicción establecida antes de la medición |
| **[Lo que aprendió la ruta](docs/findings.md)** | los hallazgos duraderos y las reglas obtenidas con esfuerzo, en su totalidad |
| **[Estado de cada herramienta](docs/tools.md)** | lo que funciona, lo que está obsoleto y la evidencia para cada uno |
| **[Defectos conocidos](docs/known-defects.md)** | todo lo que no se ha resuelto, medido y ubicado en el código |
| **[La iteración, tal como ocurrió](docs/arc-history.md)** | la historia cronológica, con las correcciones intactas |
| **[CLAUDE.md](CLAUDE.md)** | cómo trabajar aquí: los roles, las reglas y el costo de cada uno |

## Posición de la licencia

Cada etapa se ejecuta localmente y es comercialmente limpia: Pixal3D (MIT), TRELLIS.2 (MIT), VAST-AI/UniRig (MIT), SDXL (OpenRAIL++), MV-Adapter (código abierto), open3d (Apache-2.0), ai-edge-litert / MediaPipe FaceLandmarker V2 (Apache-2.0), spandrel (MIT), RealESRGAN anime6B (BSD-3), Blender, numpy, scipy, trimesh. En v0.12.0–v0.14.0, `tools/character_backends.py` aplica esta matriz de licencias comerciales de forma mecánica, junto con `tools/pbr_calibrate.py` (calibración de la rugosidad dieléctrica), `tools/albedo_delight.py` (mejora separada por frecuencia), `tools/rigid_armor_weights.py` (placa rígida y mapeo geodésico de la pared DC con signo), `tools/semantic_binding.py` + `tools/face_landmarks_478.py` + `tools/face_muscle_rig.py` + `tools/semantic_asset_adapters.py` + `tools/face_mocap_bake.py` (`semantic_binding_v1`, 478 puntos FaceMesh V2, rigging de nivel 1 a 3 de FACS/oral y JALI de 1200 bytes `FACE_PMBANK_v1`), `tools/room_compiler.py` + `tools/assemble_room.py` + `tools/verify_dual_collision.py` (colisionadores compuestos `architecture_kit` que preservan la apertura, paridad del portal de celdas enteras `WalkGrid`, costuras LOD de submilímetro `--border-lock-tol-m`, anillos de captura de traslación `~22 mm` y `charter-worlds` `room.collision.glb` de co-registro), `tools/mikktspace_tangents.py` + `tools/bake_high_to_low_warp.py` + `tools/dual_glb_pack.py` + `tools/intrinsic_svbrdf_fuse.py` + `tools/segment_3d_materials.py` + `tools/biophysical_skin_eyes.py` + `tools/compile_fur_groom.py` + `tools/microsurface_presets.py` + `tools/runtime_lod_pack.py` + `tools/godot/facet_gltf_pbr_2027_extension.gd` + `tools/unreal/facet_interchange_2027_pipeline.py` (Facet 2027 PBR Slices 1–5: tangentes de paridad C `MikkTSpace`, mejora SVBRDF consciente del conductor, segmentación de materiales 3D de 13 clases, piel translúcida protegida por folículos + poros Nyquist RNM + ojos refractivos de dos capas cerradas `IOR = 1.376`, transporte paralelo `90 deg` `KHR_materials_anisotropy` de pelo/tarjetas + micro-superficies de brillo/iridiscencia, `Godot 4.7` / `UE 5.5` de hooks en tiempo de ejecución y `< 25 MB` de reproyección 3D de multi-extensión `accessor.sparse` + empaquetado UASTC+Zstd KTX2), y `tools/cumesh_preflight.py` (Blackwell `sm_120` `CuMesh` de pico/pre-vuelo estático de VRAM).

Excluido deliberadamente, con la razón: **nvdiffrast** (no comercial; se aplica aquí mediante un mecanismo de seguridad estructural, no mediante una certificación), **Hunyuan3D-Paint** (la licencia no es válida en la UE, el Reino Unido y Corea del Sur), **MVPaint** y **TEXGen** (no hay licencia) y **UltraSharp / SUPIR / StableSR** (ampliadores no comerciales).

**El límite de la afirmación, declarado en lugar de dejado a la deriva.** Describe la **ruta registrada**: las etapas del diagrama anterior, a partir de image-to-3D. El salto de preparación de arcilla candidato aguas arriba actualmente se ejecuta en una API de nube cerrada cuyos términos este repositorio **no ha verificado**, por lo que ninguna afirmación de licencia aquí cubre un activo creado a partir de una de sus arcillas. Ese es un elemento abierto con una ruta definida para cerrarlo: el modelo local con licencia correcta es **Qwen-Image-Edit (Apache-2.0)**, y **FLUX.1-Kontext [dev] se excluye por las mismas razones que nvdiffrast**: pesos no comerciales. Ambos se verifican con el catálogo de modelos del estudio en lugar de recordarse; el razonamiento está en [preparación del concepto](docs/concept-prep.md).

## Modelo de confianza y amenazas

facet se ejecuta completamente en su propia máquina; cada herramienta es un script que se ejecuta en las rutas que usted escribe, por lo que la pregunta importante no es *qué permisos solicita esta aplicación*, sino *qué hacen estos scripts en su máquina*. La respuesta se obtiene mediante la medición, y cada ejecución se puede repetir; la política completa se encuentra en [SECURITY.md](SECURITY.md):

- **Datos afectados:** mallas, texturas, imágenes y JSON en el disco local, en las rutas que se pasan en la línea de comandos. Además, `docs/index/facet.db`, que es *derivado*; no contiene nada que no fuera ya un archivo en este repositorio, y `facet_index.py build` lo regenera desde cero.
- **Datos NO afectados:** nunca se tocan credenciales. Nada aquí lee, almacena ni transmite un token, clave o contraseña, y ninguno está presente en el árbol; se realiza una búsqueda de claves con prefijo de proveedor, GitHub PAT, tokens de Slack, ID de clave de AWS, bloques de clave privada, tokens de portador y asignaciones en línea `api_key`/`password`, **cero coincidencias**, no se rastrea ningún archivo con formato de credencial.
- **No hay telemetría.** No se recopila ni se envía nada. No hay opción de exclusión porque no hay nada de lo que excluirse.
- **Salida de red:** de los 191 scripts de Python que hay en `tools/`, solo dos abren un socket: `restylize_views.py` y `texpass_brush.py`, y ambos llaman a una API HTTP ComfyUI en `--host`, **por defecto `127.0.0.1:8188`** (`brush_cloud_step.py` y `e12_pair_cloud_step.py` crean archivos JSON de flujo de trabajo local sin abrir sockets, y los servidores publicados `facet-mcp` / `facet-measure` no realizan ninguna llamada de red).
- **Permisos:** usuario normal. Sin elevación de privilegios, sin instalación de servicios, sin escrituras en la configuración del sistema o en el registro.

Se revelan tres aspectos importantes en lugar de simplemente afirmarlos, porque una nota de seguridad que solo enumera garantías no es un modelo de amenazas: **las operaciones de archivo no están aisladas** en los scripts de investigación no publicados (un script escribe donde sus argumentos indican); **los scripts y transcripciones de experimentos históricos registran las rutas de la estación de trabajo**: los puntos de entrada de la ruta activa (`reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, `texpass_loop.ps1`) ahora resuelven `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON` y `$BLENDER`, y se detienen con un código de salida `4` (`REFUSED`) si no están definidos (`T104`), mientras que 112 ocurrencias históricas en 24 scripts de reproducción en `tools/` conservan las rutas de procedencia `E:\AI\...`; y **los fallos inesperados se manifiestan como rastreos de Python en los scripts de investigación no publicados**, sin ninguna puerta de enlace `--debug`. Las detenciones deliberadas son mensajes `ANDON:` que contienen la medición que las activó. Ese es el contrato del instrumento de investigación, y [SHIP_GATE.md](SHIP_GATE.md) registra exactamente cuándo deja de ser suficiente, lo que para los tres comandos `facet-mcp` *instala* (`facet-index`, `facet-mcp`, `facet-measure`): devuelven `0` correcto / `1` error de usuario / `2` error de tiempo de ejecución; y, dado que [E22](docs/experiments/E22-ruling.md), **`4` RECHAZADO** por una puerta de enlace activada o una rama `verify` fallida, rechazando con un fallo estructurado que indica el siguiente paso en lugar de un rastreo ([E21](docs/experiments/E21-cli-contract-report.md)).

**Y las puertas en esos tres comandos ya no se pueden eliminar.** Cada ANDON en la faceta instala `raise`; un `assert` simple es una declaración que `python -O` elimina silenciosamente, y 87 de las puertas de este repositorio se podían eliminar mediante una variable de entorno hasta que E22 las convirtió. Se midió antes y después en la misma puerta, en cuatro modos de intérprete.
**Y dado que [E23](docs/experiments/E23-route-gates-report.md), tampoco se pueden eliminar las puertas de la ruta que generó los cuatro recursos aceptados**; sus **57 sitios en doce herramientas**, convertidos como un simple movimiento de archivos que ningún test había ejecutado nunca, ahora se niegan bajo `-O` y `PYTHONOPTIMIZE=1`, así como bajo un intérprete normal.
**Y dado que [E25](docs/experiments/E25-ruling.md), la clase está cerrada.** Sus **133 sitios en 43 archivos** —los instrumentos de medición que generaron las pruebas para los cuatro recursos aceptados mencionados anteriormente— se convierten de la misma manera, lo que eleva el total que `raise` a **278**.
Exactamente **uno** de los ANDON simples `assert` permanece en cualquier lugar dentro de `tools/`: `superseded/texpass_thin_mask.py`, que **nunca** se convierte, porque esas herramientas se mantienen para que cualquiera pueda ejecutarlas y observar cómo fallan de la misma manera. Este resto se fija **por nombre** en la suite de pruebas, por lo que una futura revisión no puede eliminarlo sin editar la prueba a propósito.

**Estado de soporte:** este repositorio se desarrolla de forma abierta, en un único entorno, por un único director y un par de sesiones rotativas de asesor y ejecutor. `main` es el único estado compatible. No hay canal de lanzamiento, ni política de retrocompatibilidad, ni SLA; en su lugar, existe el registro: cada afirmación está junto al código que la produce, y [docs/experiments](docs/experiments/) contiene las especificaciones, el informe y la decisión para cada una.

## Requisitos

Blender 5.x, Python 3.11+ con `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`, `spandrel`, `torch`. Se necesita una instalación local de ComfyUI solo para el pincel de retoque. Desarrollado con una RTX 5090; la capacidad de VRAM es más importante que la velocidad bruta.

**Arquitectura del entorno.** La suite, las herramientas MCP servidas (`facet-mcp` y `facet-measure`, las 8 herramientas a través de `open3d>=0.20.0` en Python 3.11–3.14), y cada ejecución de medición en un entorno Python 3.11–3.14 bloqueado (`uv.lock`). En las estaciones de trabajo que ejecutan `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` extensiones CUDA (como Python 3.13 + `torch` CUDA `sm_120`), la reconstrucción se ejecuta en `$FACET_MODELS/trellis2-env` (o una ruta explícita `-Python` / `--trellis-repo`).

CI ejecuta el subconjunto hermético de la suite en **ubuntu-latest / Python 3.12** con instalaciones fijas (`.github/workflows/ci.yml`); la capa de artefactos necesita los árboles registrados en `E:\AI\training`, que no están en git, por lo que CI los deselecciona por diseño.
Localmente, `python -m pytest` ejecuta las **1641** pruebas y `python -m pytest -m "not artifacts"` ejecuta las **1584** que reproduce CI.

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
