"""
Central logging configuration (item 7). Reviewers and the LLM client log
through `logging.getLogger(__name__)` instead of `print`, so verbosity is
controllable from one place and step-traces can be persisted to a file for
later batch review (Week 8: "look at a batch of your agent's runs").

Table/summary output in main.py stays as `print` -- that's the program's
actual report output, not a diagnostic log.
"""

from __future__ import annotations
import logging


def configure_logging(level: str = "INFO", log_file: str | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,  # allow re-configuring if called more than once (e.g. in tests)
    )
