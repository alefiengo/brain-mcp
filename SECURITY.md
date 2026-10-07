# Política de seguridad

Las correcciones se aplican a la rama `main` y a la versión vigente. No se
mantienen ramas de versiones anteriores. Instala las dependencias desde `uv.lock`.

## Reportar una vulnerabilidad

Usa el [reporte privado de GitHub](https://github.com/alefiengo/brain-mcp/security/advisories/new).
Incluye versión o commit, plataforma, impacto y pasos reproducibles con un vault
sintético. No adjuntes notas reales, índices, backups ni credenciales, y evita
publicar detalles de explotación en issues o pull requests.

## Límites de confianza

El servidor puede leer y escribir dentro del vault seleccionado. Configura una
ruta explícita por proyecto y consulta `brain://status` antes de escribir. Las
rutas de notas se validan contra el vault; índices y backups deben quedar fuera.

El contenido de las notas y las respuestas MCP pueden ser visibles para el
cliente y su proveedor de modelos. Los embeddings se calculan localmente; la
primera búsqueda puede descargar el modelo público. Este servidor no controla
qué datos transmite el cliente MCP ni el almacenamiento de ese cliente.

Los backups e índices contienen información del vault: mantén sus permisos,
respaldo y ubicación bajo tu control y no los publiques. Las protecciones de
escritura y revisión no eliminan todas las carreras con editores externos.
Consulta los límites de concurrencia y filesystem del [README](README.md).

Consideramos vulnerabilidades el acceso fuera del vault, la exposición de
notas o backups y la corrupción de datos provocada por entradas no confiables.
Reporta problemas de clientes MCP o dependencias a sus respectivos mantenedores.
