import logging

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
# Their DEBUG output includes request content (the invoice) or response headers
LIBRARY_LOGGERS = ("anthropic", "httpx2", "httpcore2")


def setup_logging(level: int | str = logging.INFO) -> None:
    """Configure the root logger to write to the console (stderr)."""
    logging.basicConfig(level=level, format=LOG_FORMAT, datefmt=DATE_FORMAT)
    if isinstance(level, str):
        level = logging.getLevelNamesMapping()[level]
    for name in LIBRARY_LOGGERS:
        logging.getLogger(name).setLevel(max(level, logging.INFO))
