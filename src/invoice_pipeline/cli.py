import sys

import psycopg
from anthropic import Anthropic, AuthenticationError, PermissionDeniedError

from invoice_pipeline.config import ConfigError, load_settings
from invoice_pipeline.logging_config import setup_logging
from invoice_pipeline.pipeline import run


def main() -> None:
    """Entry point: extract every new invoice in the raw folder."""
    try:
        settings = load_settings()
        setup_logging(settings.log_level)
        client = Anthropic(api_key=settings.anthropic_api_key)
        try:
            conn = psycopg.connect(
                settings.database_url, autocommit=True, connect_timeout=10
            )
        except psycopg.OperationalError:
            sys.exit("Error: could not connect to the database")
        with conn:
            run(settings, client, conn)
    except (ConfigError, FileNotFoundError) as e:
        sys.exit(f"Error: {e}")
    except psycopg.Error as e:
        sys.exit(f"Error: database error ({type(e).__name__})")
    except AuthenticationError:
        sys.exit("Error: Anthropic API key rejected (401)")
    except PermissionDeniedError:
        sys.exit("Error: Anthropic API permission denied (403)")
