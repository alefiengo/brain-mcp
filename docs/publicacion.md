# Publicación

El repositorio público comienza con una única versión inicial saneada. El
historial de desarrollo anterior y sus índices se conservan fuera del remoto
público. No se deben enviar ramas, tags ni bundles de ese historial.

## Validación antes de publicar

```bash
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest
uv build
```

Instala el wheel en un entorno temporal y prueba `brain-mcp --project DIR --check`
fuera del checkout, con `brain.toml` apuntando a un vault sintético. Los índices
predeterminados deben quedar dentro del proyecto y fuera del vault y del entorno
de instalación. En modo legado corresponden a `<cwd>/.brain`.

Revisa que el wheel declare `License-Expression: MIT`, incluya `LICENSE` y no
contenga índices, backups ni configuraciones privadas. La distribución fuente
debe incluir los fixtures sintéticos necesarios para ejecutar las pruebas.

Antes de enviar cambios, revisa `git diff --check`, `git status` y los archivos
versionados. `.brain/`, `.env`, vaults personales y configuraciones de clientes
no se publican. El contenido del historial también forma parte de la publicación.

## GitHub

- Rama `main`: pull requests obligatorios, conversaciones resueltas e historial
  lineal; bloquear force pushes y eliminación, sin excepciones para administradores.
- Checks requeridos: `quality (3.12)` y `quality (3.14)`, con rama actualizada.
- Permitir squash y rebase, y eliminar automáticamente las ramas fusionadas.
- Activar Dependabot, alertas de dependencias y reportes privados de vulnerabilidades.
- Mantener descripción, temas, políticas y formularios alineados con el proyecto.

La configuración de CI no acredita una ejecución exitosa. Verifica el resultado
real en GitHub; si Actions está deshabilitado en la cuenta, resuelve esa restricción
antes de fusionar nuevos pull requests. No debilites la protección para evitarla.

## Versiones

Antes de crear un tag, revisa versión de `pyproject.toml`, pruebas y artefactos.
Publica notas breves con comportamiento, compatibilidad y límites relevantes.
Para la primera versión usa `v0.1.0`; publicar el repositorio no implica publicar
el paquete en PyPI. No inventes un changelog de etapas privadas del desarrollo.
