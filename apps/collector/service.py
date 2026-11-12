"""Multi-source collector service entry point."""

from __future__ import annotations

from chronicle.config import settings
from chronicle.logging import ErrorCategory, get_logger, log_exception
from collectors.registry import build_default_registry
from collectors.runner import CollectorRunner

logger = get_logger(__name__)


def main() -> None:
    """Run the pluggable collector loop."""
    try:
        runner = CollectorRunner(settings, build_default_registry())
        runner.loop_forever()
    except KeyboardInterrupt:
        logger.info("Collector service stopped by user")
    except Exception as exc:
        log_exception(logger, ErrorCategory.SYSTEM, "Collector service crashed", exc)
        raise


if __name__ == "__main__":
    main()
