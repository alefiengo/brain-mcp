# Arquitectura y contrato

brain-mcp es un servidor MCP local sobre un vault de Markdown compatible con
Obsidian. Usa transporte stdio y no expone un servicio HTTP. Un proceso mantiene
un único vault, seleccionado explícitamente antes de abrir recursos.

## Componentes

| Módulo | Responsabilidad |
| --- | --- |
| `cli.py`, `config.py` | Entrada, validación y selección de proyecto/vault. |
| `server.py`, `tools.py` | Registro MCP, recurso de estado y herramientas. |
| `runtime.py` | Recursos por instancia, reserva de índices y cierre. |
| `vault.py` | Rutas, frontmatter, lecturas y escrituras con backups. |
| `index.py`, `semantic.py`, `index_state.py` | FTS5, embeddings, identidad del vault y reindexación. |
| `watcher.py` | Observación de cambios y recuperación mediante escaneos. |
| `graph.py`, `daily.py` | Backlinks, tags y resúmenes diarios. |

## Invariantes

1. El vault es la fuente de verdad; los índices derivados pueden reconstruirse.
2. Cada ruta de nota se resuelve y valida dentro del vault. Traversal se rechaza.
3. Crear o actualizar notas conserva frontmatter YAML válido y claves existentes.
4. Reemplazar contenido no vacío requiere un backup exacto antes de publicar.
5. Las herramientas exponen errores semánticos mediante `ToolError`.
6. Índices y backups quedan fuera del vault y no dependen del paquete instalado.
7. Las pruebas automatizadas usan únicamente vaults sintéticos.

## Configuración y ciclo de vida

`--project DIR` carga exclusivamente `DIR/brain.toml`. No busca en padres ni
recurre a variables globales. Las rutas relativas se resuelven desde el proyecto.
Los índices predeterminados se guardan en `.brain/projects/<hash>` del proyecto;
`index_dir` o `--index-dir` permiten seleccionar otra ubicación fuera del vault.

Sin `--project`, `VAULT_PATH` es obligatoria y `BRAIN_INDEX_DIR` puede sustituir
`<cwd>/.brain`. El modo recomendado para clientes es el explícito por proyecto.
Un proceso reserva su directorio de índices; clientes concurrentes necesitan
directorios distintos. `brain://status` expone la configuración y estado efectivos.

FTS5 se construye al iniciar. El modelo semántico se carga bajo demanda y la
búsqueda combina ambos rankings mediante Reciprocal Rank Fusion. Si el modelo
falla, la búsqueda conserva coincidencias literales cuando existen. El watcher
reintenta errores temporales y el cierre libera recursos por instancia.

## Integridad y límites

Las escrituras usan archivos temporales, sincronización y publicación atómica.
La creación no sobrescribe una ruta ocupada y las actualizaciones pueden exigir
una revisión SHA-256. El YAML actualizado conserva claves y valores, pero puede
normalizar formato y comentarios; los backups preservan los bytes originales.

La comparación con editores externos es optimista. Índices separados no reflejan
necesariamente el mismo instante durante cambios. El modelo representa título,
tags y los primeros 1000 caracteres del cuerpo; FTS5 indexa todo el cuerpo.
Consulta el [README](../README.md) para límites de filesystem, concurrencia,
recuperación y evaluación de calidad, y [SECURITY.md](../SECURITY.md) para privacidad.
