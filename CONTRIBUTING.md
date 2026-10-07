# Contribuir a brain-mcp

Requiere Python >=3.12 y uv. Desde el clon:

```bash
uv sync --locked
git config core.hooksPath .githooks
uv run ruff check --fix
uv run ruff format
uv run pytest
```

El hook es local a cada clon. La suite exige cobertura >=90%; la primera
prueba semántica necesita descargar el modelo. Usar únicamente los vaults
sintéticos de `tests/fixtures/`, copiándolos a temporales para escrituras.

Antes de modificar código, leer [AGENTS.md](AGENTS.md), la
[arquitectura](docs/arquitectura.md) y los [próximos pasos](docs/roadmap.md).
Usa commits coherentes con títulos que expliquen el cambio, siguiendo
Conventional Commits (`feat`, `fix`, `docs`, `chore`). Los cambios incompatibles
con herramientas o configuración deben declararse explícitamente.

En un pull request, explicar el problema, el comportamiento resultante y la
validación. Agregar regresiones para cambios de comportamiento. Para comprobar
la distribución ejecutar `uv build` y seguir la prueba del wheel descrita en
[publicación](docs/publicacion.md).

Los índices, backups, vaults personales y configuraciones locales quedan fuera
de Git y del paquete. Evitar rutas personales o contenido privado en ejemplos,
logs y reportes. Consultar [SECURITY.md](SECURITY.md) para vulnerabilidades.

## Pull requests

Trabaja en una rama y abre un pull request hacia `main`. Describe el problema,
el comportamiento resultante y las comprobaciones ejecutadas. Usa únicamente
fixtures sintéticos en los ejemplos y pruebas. Mantén actualizada la documentación
cuando cambien herramientas, configuración o comportamiento público.

La rama principal exige pull request, conversaciones resueltas y los checks
`quality (3.12)` y `quality (3.14)` con la rama actualizada. No requiere aprobación
de otra persona mientras el proyecto tenga un único mantenedor. Los merges usan
squash o rebase; las ramas completadas se eliminan automáticamente.

Para dependencias usa `uv`, conserva `uv.lock` y evita actualizaciones ajenas al
cambio. Ejecuta `uv build` antes de proponer cambios de distribución. Consulta la
[guía de publicación](docs/publicacion.md) para validar wheel y metadatos.
