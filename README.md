# invoice-pipeline

## Local database

Requires Docker (Docker Desktop on macOS) running.

Set `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` and `DATABASE_URL` in `.env` (see `.env.example`). Tip: generate a password with `openssl rand -hex 24` (avoids characters that break the URL or need quoting).

```bash
docker compose up -d
docker compose ps
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose down
docker compose down -v
```

- `up -d`: start the database.
- `ps`: wait until the status is `healthy`.
- `exec ... psql`: open a SQL shell.
- `down`: stop (data is kept).
- `down -v`: stop and DELETE all data.

The database listens on `127.0.0.1:5434` (only reachable from this machine).

Once the container is `healthy`, apply the database migrations:

```bash
uv run alembic upgrade head
```

Tests that need a database use a separate one (`invoice_test`), never the dev database. Create it once and set `TEST_DATABASE_URL` in `.env` (same as `DATABASE_URL` but ending in `/invoice_test`):

```bash
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" invoice_test'
```

Database tests are skipped if `TEST_DATABASE_URL` is not set or the database is not reachable. The database name must end in `_test`.

`POSTGRES_*` values are only applied the first time the volume is created; changing them later has no effect unless the volume is recreated.

## Usage

Requires `ANTHROPIC_API_KEY` and `DATABASE_URL` in `.env` (see `.env.example`), and the database running and migrated (`uv run alembic upgrade head`).

Optional `.env` variables: `DATA_DIR` (default `data`), `LOG_LEVEL` (default `INFO`) and `EXTRACTION_MODEL` (default `claude-haiku-5-5`).

Put the invoices (`.pdf`, `.jpg`, `.jpeg`, `.png`) in `data/raw/` (it must exist; the run stops with an error otherwise) and run:

```bash
uv run invoice-pipeline
```

Each new file is extracted with the Claude API and loaded into `raw.files` and `raw.extractions`. Files already processed (matched by content hash) are skipped on later runs. Other file types are recorded as unsupported and skipped.
