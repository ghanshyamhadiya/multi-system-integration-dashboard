# Operating Integration Hub

## Architecture

Run one Hub container on a single Linux host with a persistent local Docker volume. The app owns SQLite and the interval scheduler. Serve the compiled frontend and API together through Caddy. Do not share the SQLite file across hosts. The container runs as UID 10001 with a read-only root filesystem. Do not put secrets, live databases or backups in the build context.

## First deployment

1. Configure DNS for the hostname and allow incoming HTTP and HTTPS traffic on ports 80 and 443. Install Docker Engine and Docker Compose v2 with support for `--wait`. Ensure subnet 172.29.87.0/24 is available. If you change it, update Caddy's address and the matching trusted proxy address together.
2. Copy this directory to `/opt/integration-hub` on the host. Copy `.env.example` to `.env`, set `HUB_DOMAIN` to a hostname without a scheme, then set `HUB_IMAGE` to the verified GHCR digest from the main build. Authenticate the host to GHCR if the package is private. Restrict this directory to the deploy operator.
3. Replace the sample JSONPlaceholder feed with the intended HTTPS user endpoint before syncing real records. It must return an array of objects with id, name and email. Scheduled sync starts disabled on a new installation.
4. From the deployment directory, run the following.

```sh
docker compose config --quiet
docker compose pull
docker compose up -d --wait hub
docker compose exec hub python manage.py bootstrap owner
docker compose up -d --wait
```

Skip bootstrap for a restored database that already has accounts. Sign in over HTTPS. Verify the intended accounts, roles and schedule. The proxy handles TLS and limits uploads to 6 MB at the HTTP layer. CSV files remain limited to 5 MiB. The app port is private. Production disables the schema and API documentation endpoints and requires an HTTPS origin.

## Migrations and recovery

For bare Python installs, use the backend directory with the correct `DB_PATH`. The default path is relative to the current directory. Before upgrading, stop writers and run `python migrate.py --backup /protected/location/before.db` with the new code. For older releases, copy a consistent snapshot with SQLite's backup utility before starting any new container. Protect backups as strictly as live data.

Startup and the account CLI apply numbered SQL files in one immediate transaction. Revision 001 supports empty and unversioned Phase 1–3 databases. Revision 002 indexes authentication history. Unknown future revisions and incompatible schemas stop startup. Run `python migrate.py` to apply changes explicitly. Append new revisions in numeric order. Keep previous files unchanged.

To restore a verified SQLite backup into the production volume, first stop and remove the Hub container without deleting the volume. Preserve the existing database and sidecars separately. Select a compatible image that supports `migrate.py --restore` in `.env`. From the deployment directory run these commands, replacing the example backup path. This deliberately refuses to overwrite an existing database. Use the same procedure to import an older installation into a fresh volume.

```sh
docker compose stop proxy hub
docker compose rm -f hub
docker compose run --rm --no-deps -T hub python migrate.py --restore < backups/verified.db
docker compose up -d --wait
```

Before restoring to a used volume, move the stopped database and its sidecars into a separate protected recovery directory on that volume. For a fresh empty database, bootstrap only after verifying the mount. Restore verifies integrity, migrates the staged database and installs it only after deleting sessions, clearing sync leases and pausing the automatic schedule. It requires a local filesystem supporting hard links. Review restored account permissions before accepting traffic and re-enable the intended interval manually. Changes made after the snapshot are absent from the restored database. Keep encrypted backups off the host and exercise recovery regularly. Never use `down -v` to perform an upgrade.

## Delivery

The GitHub Actions workflow runs the backend and frontend suites and a production-mode HTTPS browser test, builds a container, probes the dashboard and authentication boundary, recreates the container to check storage, and validates the Caddy configuration. The same publish script runs against a temporary registry on the CI runner, verifies a pull by manifest digest and compares the result to the tested local image. Only a passing push to main publishes to GitHub Container Registry. Configure repository package write access. The job summary contains the immutable image reference.

Subsequent deployment is opt-in. Protect the GitHub production environment with review and main-only deployment rules. Set environment secrets `DEPLOY_TARGET` (user@host), `DEPLOY_KEY` (dedicated private key) and `DEPLOY_KNOWN_HOSTS` (independently verified host keys). Then set repository variable `ENABLE_DEPLOY=true`. Use a restricted deployment account. Update host configuration files separately if the proxy, Compose or release script changes.

The release script pulls the digest, snapshots the running database, stores a protected copy of the prior configuration and waits for the new app to become healthy. Run it manually with `sh release.sh ghcr.io/OWNER/REPO@sha256:DIGEST` after replacing the placeholders. If a rollout fails, inspect logs and use the recovery procedure with matching configuration and data. Review writes since the snapshot before restoring. There is no automatic destructive rollback.

## Operations

- Monitor `/health/live` for process availability and `/health/ready` for SQLite and migration readiness. Neither endpoint depends on the upstream feed.
- Check `docker compose ps` and `docker compose logs --tail=100 hub`. Check scheduled outcomes in Account → Audit history. Monitor free disk space, certificate renewal and backup age.
- Review dependency updates and rotate credentials regularly. Logs, audit retention, alert routing and external backups are operator responsibilities.
