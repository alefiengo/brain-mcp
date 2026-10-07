# brain-mcp

[![Licencia MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

MCP server "cerebro personal" sobre un vault de Obsidian: el agente puede
buscar, leer, crear y actualizar notas, navegar el grafo de backlinks/tags y
consultar daily notes. El vault es la única fuente de verdad; el server solo
mantiene índices derivados (FTS5 + vectorial) fuera del vault.

## Quickstart

Requiere Python 3.12 o posterior y uv. Desde un clon del repositorio:

```bash
git clone https://github.com/alefiengo/brain-mcp.git
cd brain-mcp
uv sync --locked
```

Para instalar sin depender del checkout, construir e instalar el wheel:

```bash
uv build --wheel
uv tool install dist/brain_mcp-0.1.0-py3-none-any.whl
```

Con esa instalación, usar `brain-mcp` directamente en lugar de `uv run --locked brain-mcp`. En cada proyecto crear
`brain.toml` a partir de [brain.example.toml](brain.example.toml):

```toml
[brain]
vault = "/ruta/al/vault-de-este-proyecto"
```

Comprobar antes de conectar el cliente:

```bash
uv run --locked brain-mcp --project /ruta/al/proyecto --check
uv run --locked brain-mcp --project /ruta/al/proyecto
```

El segundo comando sirve stdio y espera un cliente MCP. `--check` imprime las
rutas resueltas sin abrir índices ni iniciar un watcher.

## Tools

| Tool | Descripción |
| --- | --- |
| `search(query)` | Búsqueda híbrida: FTS5 (literal) + embeddings locales (semántica), con score y snippet. |
| `read_note(path)` | Lee frontmatter completo, cuerpo y revisión del archivo. |
| `create_note(path, content, tags)` | Crea una nota con frontmatter automático (`title`, `created`, `updated`, `tags`). |
| `update_note(path, text, heading, expected_revision)` | Agrega texto o reemplaza una sección con backup; acepta la revisión leída para rechazar ediciones obsoletas. |
| `list_recent(limit)` | Notas modificadas más recientemente. |
| `get_backlinks(path)` | Notas que enlazan a una nota (wiki-links `[[...]]` y links `[texto](x.md)`). |
| `get_tags()` | Tags agregados por frecuencia. |
| `daily_summary(date)` | Resumen del día: daily note + tareas `- [ ]` / `- [x]`. |

## Configuración por proyecto

`--project DIR` carga **únicamente** `DIR/brain.toml`. No busca en directorios
padres y no utiliza `VAULT_PATH` ni `BRAIN_INDEX_DIR` heredadas. Si la declaración
falta o es inválida, no arranca: nunca selecciona otro vault silenciosamente.

Las rutas relativas de `vault` e `index_dir` se resuelven desde el proyecto,
independientemente del cwd del servidor. `vault` es obligatorio. `index_dir`
es opcional y debe quedar fuera del vault; por defecto usa
`<proyecto>/.brain/projects/<SHA-256 del proyecto y vault>`.
Para dos clientes simultáneos del mismo proyecto, pasar un `--index-dir`
explícito distinto en el comando de cada cliente, por ejemplo
`--index-dir /ruta/al/proyecto/.brain/mi-proyecto-codex` y otro terminado en
`-opencode`. Este argumento sustituye solo el directorio de índices, nunca el
vault. La lease impide compartir un índice entre procesos activos.

`brain://status` muestra proyecto, vault e índices efectivos. Consultarlo antes
de escribir. La asociación queda fija durante el proceso: cambiar `brain.toml`
requiere reiniciar el servidor. `--project` es una selección explícita, no detecta
por sí solo qué repositorio está abierto en la interfaz del cliente.

Sin `--project` se conserva el modo legado: `VAULT_PATH` requerida y
`BRAIN_INDEX_DIR` opcional (default `<cwd>/.brain`). No instalar ese modo como
MCP global si se trabaja con distintos proyectos.

## Integración con clientes MCP

Registrar un servidor stdio en la configuración del proyecto del cliente.
Adaptar las rutas absolutas y el nombre del proyecto en este ejemplo de
comando y argumentos para una instalación mediante wheel:

```json
{
  "command": "/ruta/al/bin/brain-mcp",
  "args": ["--project", "/ruta/al/proyecto"]
}
```

Si se ejecuta desde el checkout, el comando equivalente es:

```bash
uv run --locked --directory /ruta/al/brain-mcp brain-mcp --project /ruta/al/proyecto
```

El esquema de registro depende del cliente MCP. Usar una ruta absoluta para
`--project`, reiniciar el servidor tras cambiar la configuración y consultar
`brain://status` antes de escribir. Cada cliente concurrente necesita su propio
`--index-dir`. El directorio del checkout no identifica el proyecto del usuario.

## Demo reproducible

Los fixtures incluidos son sintéticos. Copiar el vault para probar escrituras
sin modificar los archivos de tests; ejecutar desde el checkout:

```bash
mkdir -p /tmp/brain-mcp-demo
cp -R tests/fixtures/vault /tmp/brain-mcp-demo/vault
VAULT_PATH=/tmp/brain-mcp-demo/vault BRAIN_INDEX_DIR=/tmp/brain-mcp-demo/.brain uv run --locked brain-mcp --check
```

Quitar `--check` para servir stdio. Las notas de ejemplo incluyen frontmatter,
wiki-links, tags y una daily note. El vault propio puede organizarse libremente;
`daily_summary` busca `daily/YYYY-MM-DD.md`.

## Desarrollo

```bash
uv run ruff check --fix   # lint (E,W,F,I,UP,B,SIM, line-length 100)
uv run ruff format        # format
uv run pytest             # tests + cobertura (mínimo 90%)
```

Activar el hook en cada clon con `git config core.hooksPath .githooks`. El hook
corre los tres pasos en cada commit. Consulta [CONTRIBUTING.md](CONTRIBUTING.md),
la [arquitectura](docs/arquitectura.md) y los [próximos pasos](docs/roadmap.md).

## Estructura del repositorio

- `src/brain_mcp/`: servidor, tools, acceso al vault e índices.
- `tests/`: regresiones y vaults sintéticos en `tests/fixtures/`.
- `docs/`: arquitectura, próximos pasos y [guía de publicación](docs/publicacion.md).
- `.github/`: CI, Dependabot, formularios de issues y plantilla de pull request.
- `.githooks/`: hook opcional de desarrollo.
- `brain.example.toml`: configuración para copiar en cada proyecto.
- `AGENTS.md`: instrucciones para agentes y colaboradores.
- `pyproject.toml` y `uv.lock`: metadatos, dependencias y configuración de calidad.
- `LICENSE`, `SECURITY.md` y `CONTRIBUTING.md`: licencia y políticas del proyecto.

`.brain/` contiene índices y backups locales y queda excluido de Git.

## Arquitectura

- Transporte stdio (FastMCP). Sin HTTP.
- Los índices (FTS5 en `<index_dir>/fts.db`, vectorial con sqlite-vec en
  `<index_dir>/index.db`) son derivados y re-indexables on demand (incremental por
  digest SHA-256 del contenido). Borrarlos no pierde datos del vault.
- **Watcher**: al arrancar, el server observa el vault y re-indexa en
  background ante cualquier cambio de `.md` — las búsquedas reflejan
  modificaciones sin re-indexación manual. Un escaneo periódico recupera
  eventos perdidos y reintenta errores temporales.
- Embeddings locales con `fastembed`
  (`paraphrase-multilingual-MiniLM-L12-v2`, 384 dims); sin llamadas de red en
  runtime (solo el primer download del modelo).
- Backups exactos de escrituras destructivas: `<BRAIN_INDEX_DIR>/backup/`.
- `Config` valida las rutas antes de abrir recursos; `BrainRuntime` pertenece a
  una instancia MCP y cierra watcher/conexiones incluso ante fallos.
- `brain://status` informa si el watcher está activo y si la búsqueda semántica
  está lista, sin cargar o degradada.

## Operación y recuperación

El server arranca con FTS5 sin cargar el modelo de embeddings. La primera
búsqueda intenta cargarlo y puede descargarlo si no existe en caché. Si el
modelo falla, conserva los resultados literales disponibles y registra la
causa en stderr; si tampoco hay resultados literales, devuelve un ToolError
que explica la limitación. Una búsqueda posterior reintenta la parte semántica.
Los logs van a stderr para preservar el protocolo MCP en stdout.

Cada proceso reserva `BRAIN_INDEX_DIR` mediante una transacción SQLite en
`session.db`. Un segundo proceso con ese directorio falla al arrancar; usa un
directorio diferente para otro vault. La reserva se libera al cerrar o al
terminar el proceso. Los índices guardan la identidad del vault y rechazan
accesos de instancias antiguas después de reasignar una base.

Para reconstruir índices, detén el server, mueve `fts.db` e `index.db` a otro
directorio y vuelve a arrancarlo. FTS5 se reconstruye al iniciar; el vectorial
en la primera búsqueda. Conserva `backup/`: contiene los archivos originales,
incluidos comentarios YAML y saltos de línea. Para restaurar una nota, detén
el server, identifica su backup y copia ese archivo a la ruta correspondiente
del vault; al reiniciar se actualizarán los índices.

Las notas se publican completas mediante un archivo temporal en el mismo
directorio, fsync y reemplazo atómico. La creación usa publicación exclusiva y
no sobrescribe una ruta ocupada por otro creador. Una actualización con YAML
inválido se rechaza. Los encabezados dentro de bloques de código no se tratan
como secciones editables. El YAML de las notas actualizadas se serializa de
nuevo: conserva claves y valores, pero normaliza formato y comentarios.

Para editar contenido que acabas de leer, pasa a `update_note` el
`expected_revision` incluido en `read_note`. Si alguien modificó la nota desde
esa lectura, el server rechaza la edición y pide volver a leerla. También
compara los bytes inmediatamente antes de publicar una actualización.

## Límites explícitos

- La concurrencia de tools y watcher está serializada por instancia. La
  comparación con editores externos es optimista: no existe una operación de
  filesystem que compare y reemplace bytes atómicamente. Un editor que escriba
  entre la última comparación y el reemplazo aún puede competir. Mantén un solo
  proceso escritor por vault y vuelve a leer tras un conflicto.
- La durabilidad y publicación exclusiva requieren un filesystem local que
  soporte enlaces duros y reemplazo atómico; fsync de directorios se usa en
  POSIX. Las garantías ante fallos se prueban en Linux. No se garantiza el
  comportamiento de unidades de red o sincronizadores externos.
- La búsqueda semántica representa título, tags y los primeros 1000 caracteres
  del cuerpo. FTS5 indexa el cuerpo completo. Todavía no hay fragmentación de
  notas largas ni una evaluación basada en un vault real.
- La indexación compara snapshots de cada nota; los dos índices se actualizan
  en transacciones independientes. Durante cambios externos no representan
  necesariamente el mismo instante del vault. La siguiente búsqueda o escaneo
  converge al contenido actual.
- Cada escaneo lee el contenido para detectar cambios incluso si el mtime no
  cambia. El costo crece con el tamaño del vault; no hay un benchmark de escala.
- Los backups no tienen eliminación automática. Vigila su espacio en disco.

## Verificación de calidad

CI instala las dependencias de `uv.lock`, ejecuta lint, formato, tests con
cobertura mínima de 90% y construye el paquete. Incluye pruebas de fallos de
escritura, rollback de índices, conflictos externos, aislamiento MCP y cierre
de recursos. Los tests semánticos usan el modelo real; un entorno nuevo necesita
red para descargarlo. Las pruebas de resiliencia usan embeddings controlados
para que los fallos inyectados sean reproducibles.

La evaluación de recuperación usa 14 notas sintéticas, seis consultas
parafraseadas (incluida una en inglés) y etiquetas de relevancia. Exige
recall@3 de 1,0 y MRR >=0,8. Para ver las métricas:

```bash
uv run pytest tests/test_retrieval.py --no-cov -s
```

El corpus es un control de regresión pequeño, no una medida de calidad general.
Añade notas distractoras y consultas etiquetadas antes de cambiar el modelo,
el umbral o la fusión de rankings.

Los reportes de vulnerabilidades siguen [SECURITY.md](SECURITY.md).

## Licencia

[MIT](LICENSE). La licencia cubre este código; las dependencias y los modelos
de embeddings mantienen sus propias licencias.
