"""Maintenance CLI: `skillproof-agents api|worker|reindex-memory|resync-memory`."""

import argparse
import asyncio

from skillproof_agents.application.memory.service import MemoryService
from skillproof_agents.config import get_settings
from skillproof_agents.infrastructure.logging import configure_logging
from skillproof_agents.ioc import make_container


async def _memory(action: str) -> None:
    settings = get_settings()
    configure_logging(log_format=settings.log_format, level=settings.log_level)
    container = make_container(settings)
    try:
        memory = await container.get(MemoryService)
        count = await (memory.reindex_all() if action == "reindex" else memory.resync(limit=10_000))
        print(f"{action}: {count} rules indexed")  # noqa: T201 - CLI output
    finally:
        await container.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="skillproof-agents")
    parser.add_argument("command", choices=["api", "worker", "reindex-memory", "resync-memory"])
    args = parser.parse_args()
    if args.command == "api":
        from skillproof_agents.main import run

        run()
    elif args.command == "worker":
        from skillproof_agents.presentation.worker.main import main as worker_main

        worker_main()
    else:
        asyncio.run(_memory("reindex" if args.command == "reindex-memory" else "resync"))


if __name__ == "__main__":
    main()
