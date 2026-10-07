"""Entry point `brain-mcp` (stdio)."""

import argparse
import json
import logging
import sys

from brain_mcp.config import Config
from brain_mcp.runtime import BrainRuntime
from brain_mcp.server import create_server
from brain_mcp.vault import VaultError

__version__ = __import__("brain_mcp").__version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brain-mcp",
        description="'Personal brain' MCP server over an Obsidian vault.",
        epilog=(
            "Recommended: --project /path/to/project with brain.toml. "
            "Legacy: VAULT_PATH and BRAIN_INDEX_DIR."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--project", metavar="DIR", help="Project with brain.toml (without global fallback)"
    )
    parser.add_argument(
        "--check", action="store_true", help="Validate paths without starting the server"
    )
    parser.add_argument(
        "--index-dir", metavar="DIR", help="Indexes for this client (requires --project)"
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.index_dir is not None and args.project is None:
        parser.error("--index-dir requires --project")
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    try:
        config = (
            Config.from_project(args.project, index_dir=args.index_dir)
            if args.project is not None
            else Config.from_env()
        )
        if args.check:
            print(
                json.dumps(
                    {
                        "project": str(config.project_path) if config.project_path else None,
                        "vault": str(config.vault_path),
                        "index_dir": str(config.index_dir),
                    },
                    ensure_ascii=False,
                )
            )
            return
        with BrainRuntime(config) as runtime:
            create_server(runtime).run(transport="stdio")
    except (VaultError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
