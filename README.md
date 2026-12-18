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

`POSTGRES_*` values are only applied the first time the volume is created; changing them later has no effect unless the volume is recreated.
