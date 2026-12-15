import sys

from anthropic import Anthropic

from invoice_pipeline.config import ConfigError, load_settings
from invoice_pipeline.logging_config import setup_logging
from invoice_pipeline.pipeline import run


def main() -> None:
    """Entry point: extract every new invoice in the raw folder."""
    try:
        settings = load_settings()
        setup_logging(settings.log_level)
        client = Anthropic(api_key=settings.anthropic_api_key)
        run(settings, client)
    except (ConfigError, FileNotFoundError) as e:
        sys.exit(f"Error: {e}")
