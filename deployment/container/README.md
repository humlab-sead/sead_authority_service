# SEAD Authority Service — Rootless Podman Deployment

This bundle runs the SEAD Authority Service with rootless Podman. It preserves
the existing runtime settings: the GHCR image and tag convention, `.env`
inputs, the read-only `config/` mount, the writable `logs/` and `cache/` mounts, host
port `8024`, and the `/is_alive` health endpoint.

Image publication is automated for `staging` and release tags, and manual
development builds remain available from the checkout. Pushes to `staging`
publish the `staging` tag; a semantic-release release on `main` publishes the
release tag and `latest`. The GitHub Actions workflow
(`.github/workflows/build.yml`) uses Podman for both jobs.

## Requirements

- Linux host with Podman (validated with 5.7.0) and podman-compose (validated with 1.5.0).
- One rootless deployment user. Do not run these commands as root.
- No Docker is needed or used.

## Layout

The deployment runtime lives in `~/container` for the deployment user:

```text
~/container/
├── .env                  # runtime settings and credentials (never tracked)
├── .env.example          # runtime settings template
├── podman-compose.yml    # service definition
├── Makefile              # runtime and lifecycle commands
├── service/              # systemd user unit source
├── bin/                  # sead_identity backup scripts
├── scripts/container.sh  # container and systemd service actions
├── config/               # mounted read-only at /app/config
├── logs/                 # mounted read-write at /app/logs
└── cache/                # mounted read-write at /app/cache
```

The runtime bundle contains no image build tools. The repository root
`config/` is the only tracked source for the four mounted YAML files. Run
`make setup` to create `.env` and initialize an empty mounted `config/` from
that source. The command reports missing or changed config files on later runs
and preserves them unless `SYNC_CONFIG=true` is explicitly set. Edit
`~/container/.env` with the target host's own values before starting the
service. Keep credentials out of tracked files.

`make setup` initializes a fresh directory from `config/` but does not replace a
mounted file that already exists, so a stale mount is not corrected by a normal
run. Compare the host's `config/entities.yml` with the repository before enabling
new reconciliation types, or set `SYNC_CONFIG=true` when replacement is
intended. The repository test suite checks a candidate generated from the
current checkout; it does not inspect a running host.

## First-time setup

For a deployment account that can read the checkout, initialize its runtime
directory with `make setup` from `deployment/container/`. When the deployment
account should not access the checkout, run this from the developer checkout
root instead; the first sync creates `.env` and `config/` from templates if
they are missing:

```bash
deployment/scripts/sync-to-deploy authority-service.sead.se
```

Then edit `~/container/.env` as the deployment user.

Key `.env` settings:

| Variable | Purpose | Default |
|---|---|---|
| `SEAD_AUTHORITY_ENVIRONMENT` | Runtime environment: `dev`, `staging`, `production` | `staging` |
| `SEAD_AUTHORITY_IMAGE_TAG` | Published image tag to pull and run | `staging` |
| `SEAD_AUTHORITY_PORT` | Host port published to container port 8000 | `8024` |
| `SEAD_AUTHORITY_CONTAINER_UID` / `SEAD_AUTHORITY_CONTAINER_GID` | Numeric user and group for the container process; set these to the deployment account's `id -u` and `id -g` so it can read private config files and write logs | `1000` / `1000` |
| `SEAD_AUTHORITY_OPTIONS_DATABASE_*` | SEAD database connection | — |
| `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` | Connection to the database that holds `sead_identity`; required, and may be the same database | — |
| `LLM_PROVIDER`, `OPENAI_*`, `OLLAMA_*` | LLM provider selection and keys | — |

The service does not start without the identity database settings. An existing
`~/container/config/config.yml` is not replaced by setup, so add the
`options:identity_database` block from the repository's `config/config.yml` to it.

The sample settings use the published `staging` tag. Set
`SEAD_AUTHORITY_IMAGE_TAG` to the published tag you intend to deploy. For
example, production from `main` uses `latest`.

## Sync files from a development checkout

To update an existing deployment bundle from a development checkout on the
deployment host, run the sync helper from the checkout root as a developer
account with passwordless `sudo` access to the deployment account:

```bash
deployment/scripts/sync-to-deploy authority-service.sead.se --dry-run
deployment/scripts/sync-to-deploy authority-service.sead.se
```

The helper copies runtime files from `deployment/container/` and the managed
YAML files from the repository root `config/` into the deployment user's
`~/container`. It removes obsolete bundle files and preserves the target
`.env`, `config/`, `logs/`, and `cache/`. On first sync it creates missing `.env` and
initializes an empty mounted config. Later syncs report config differences and
preserve them by default. Preview replacement with `--dry-run --sync-config`;
use `--sync-config` only when the mounted files should be replaced by the
checkout's versions. The checkout should match the source revision used for
the image. The helper installs the systemd user unit for the default
`container` directory and reloads the user manager when it is running. It does
not enable or restart the service or pull a new image. Use the lifecycle steps
below after syncing if the deployment should run a new image.

For an isolated bundle such as `container-dev`, use:

```bash
deployment/scripts/sync-to-deploy authority-service.sead.se --remote-dir container-dev
```

This does not install or reload the systemd user unit. The helper runs local
`sudo` on the current host and does not use SSH. On first sync to this
non-default directory, it creates `.env` from `.env.dev.example`. Pass
`DEPLOY_DIR=~/container-dev` to runtime Makefile commands for this directory,
for example `make pull DEPLOY_DIR=~/container-dev`.

### Separate staging instance on the same host

Staging is a disposable instance. Create it for a test and remove it afterwards.
It runs under its own rootless account, `test-authority-service.sead.se`, with
its own identity database. It must never use the shared identity database. Do not
run `make service-enable` for it, because it must not start at boot.

Run these commands in one shell on the deployment host, from the checkout root:

```bash
STAGING_USER=test-authority-service.sead.se
as_staging() { (cd / && sudo -u "$STAGING_USER" -H bash -c "cd ~; export XDG_RUNTIME_DIR=/run/user/\$(id -u); $1"); }
# Succeeds only if the running staging container publishes $STAGING_PORT.
staging_runs() { [ -n "$STAGING_PORT" ] && as_staging "podman ps --filter name=sead-authority-service --format '{{.Ports}}'" | grep -q ":$STAGING_PORT->"; }
```

**1. Prepare the account.** Stop if its `~/container` already exists.

```bash
sudo loginctl enable-linger "$STAGING_USER"
deployment/scripts/sync-to-deploy "$STAGING_USER"
as_staging 'podman info --format "{{.Host.Security.Rootless}}"'    # must print true
```

**2. Create the identity database and the settings.** Replace `<release tag>`
with the published tag to test. The database gets no published port; the service
finds it by container name on the `container_default` network.

```bash
as_staging 'bash -s' <<'SH'
set -eu; umask 077
printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 16)" > identity-test.env
. ./identity-test.env
podman network create container_default
podman run -d --name identity-test-db --network container_default --env-file identity-test.env docker.io/library/postgres:18
until podman exec identity-test-db pg_isready -q -h 127.0.0.1 -U postgres; do sleep 1; done
podman exec -i identity-test-db psql -X -q -U postgres -v ON_ERROR_STOP=1 <<SQL
create role sead_authority login password '$POSTGRES_PASSWORD';
create database sead_identity_test;
SQL
set_env() { sed -i "s|^$1=.*|$1=$2|" container/.env; grep -q "^$1=" container/.env || echo "$1=$2" >> container/.env; }
set_env SEAD_AUTHORITY_ENVIRONMENT staging
set_env SEAD_AUTHORITY_IMAGE_TAG '<release tag>'
set_env SEAD_AUTHORITY_CONTAINER_UID "$(id -u)"
set_env SEAD_AUTHORITY_CONTAINER_GID "$(id -g)"
P=SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE
set_env ${P}_HOST identity-test-db
set_env ${P}_PORT 5432
set_env ${P}_DBNAME sead_identity_test
set_env ${P}_USER sead_authority
set_env ${P}_PASSWORD "$POSTGRES_PASSWORD"
set_env SIMS_CONTRACT_REGISTRATION_TOKEN "$(openssl rand -hex 32)"
openssl rand -hex 32 > api-token    # token of the shape-shifter caller, used only in staging
set_env API_TOKEN_SHA256_SHAPE_SHIFTER "$(printf %s "$(cat api-token)" | sha256sum | cut -d' ' -f1)"
SH
schema/build_identity_sql.sh | as_staging 'podman exec -i identity-test-db psql -X -q -U postgres -d sead_identity_test'
echo "insert into sead_identity.internal_id_allocators (entity_type, next_internal_id) values ('site', 1000)" \
  | as_staging 'podman exec -i identity-test-db psql -X -q -U postgres -d sead_identity_test'
```

Then edit `~/container/.env` as the staging account:

- `SEAD_AUTHORITY_PORT`: a free host port. The example value is the production
  default. `ss -ltn` lists the ports in use.
- `SEAD_AUTHORITY_OPTIONS_DATABASE_*`: the SEAD database, with a role that cannot
  write there.
- Leave the LLM and GeoNames placeholders unless the test needs those services.

Do not copy the production registration token, any production caller token or hash,
or any production identity setting. Test clients use the token in `~/api-token` as
`SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN`. For the other callers, see
[Caller Access](../../docs/OPERATIONS.md#caller-access).

**3. Start the service.** Set `STAGING_PORT` again after each port change.

```bash
STAGING_PORT=$(as_staging "sed -n 's/^SEAD_AUTHORITY_PORT=//p' container/.env")
ss -ltnH "sport = :$STAGING_PORT"    # must print nothing; otherwise choose another port
as_staging 'cd container && make pull && make up'
as_staging 'cd container && make healthcheck && make status'    # repeat until the health check passes
```

A passing health check does not prove that staging answered, because another
service may use the port. Before you send a request that writes identity data,
confirm the database and the port:

```bash
as_staging "grep -E '^SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_(HOST|DBNAME)=' container/.env"    # identity-test-db, sead_identity_test
as_staging 'podman port identity-test-db'    # must print nothing
staging_runs && echo "staging runs on the chosen port"
```

To create one test binding set:

```bash
staging_runs && TOKEN=$(as_staging 'cat api-token')
staging_runs && BINDING_SET=$(curl -fsS "http://127.0.0.1:$STAGING_PORT/identity/resolve" -H @<(printf 'Authorization: Bearer %s' "$TOKEN") -H 'Content-Type: application/json' -d '{
  "scope_name": "sead://admin", "run_id": "staging-check", "submission_name": "staging check",
  "requests": [{"entity_type": "site", "primary_signal": {"identity_type": "business_key", "identity_value": "site_name=Staging check"}}]
}' | python3 -c 'import json, sys; print(json.load(sys.stdin)["binding_set"]["binding_set_uuid"])')
```

Choosing or changing the port is a routing change. Run the
[checks after a routing change](../../docs/OPERATIONS.md#checks-after-a-routing-change).

**Stop or remove it.** `make down` stops the service and keeps the database;
`podman start identity-test-db` followed by `make up` starts both again. The
commands below delete the disposable identity data and the staging settings.
Point any test client back to its earlier address first.

```bash
as_staging 'cd container && make down; podman rm -fv identity-test-db; podman network rm container_default; rm -rf ~/container ~/identity-test.env ~/api-token; rm -f ~/.config/systemd/user/sead-authority-service.service'
sudo loginctl disable-linger "$STAGING_USER"
```

## Pull or build the image

### Pull a published image on the deployment account

```bash
cd ~/container
make pull             # pulls SEAD_AUTHORITY_IMAGE_TAG from .env
```

The deployment account does not need the `Containerfile` or image build
script. It needs access to pull the selected GHCR image.

### Build or publish a development image from the checkout

Builds run from the developer checkout and use a separate `~/container-dev`
directory with defaults from `.env.dev.example`:

```bash
cd deployment/container
make -f Makefile.dev setup
# Edit ~/container-dev/.env with development database and provider settings.
# Set container UID/GID to the developer account's IDs.
make -f Makefile.dev build
podman login ghcr.io -u USERNAME
make -f Makefile.dev push
```

`Makefile.dev` includes the runtime `Makefile` and adds `build` and `push`.
Those targets default to the `dev` ref and a `dev`-prefixed tag; set
`DEV_IMAGE_TAG=dev-name` to choose another development tag, for example
`make -f Makefile.dev push DEV_IMAGE_TAG=dev-name`. They refuse tags that do
not start with `dev`. The builder always uses the selected GitHub ref, not
uncommitted source from the checkout.

The developer Makefile's `service-install` and `service-enable` targets use a
separate `sead-authority-service-dev` unit for `~/container-dev`.

The GitHub Actions workflow remains the build and publication path for
`staging` and release tags. Use the developer Makefile for development images
or local image checks.

## Lifecycle

From `~/container`:

```bash
make up               # start
make down             # stop
make restart          # restart
make logs             # follow logs
make status           # container status
make config           # render the resolved compose configuration
make healthcheck      # curl /is_alive on the host port
```

These targets, `service-install`, `service-enable` and the systemd unit all call
`scripts/container.sh`. `up` and `restart` pull the image if it is not present,
and stop with a message, leaving a running container up, when a mounted config
file is missing or the pull fails. The script also has service actions without a
Makefile target, such as `scripts/container.sh service restart`; run
`scripts/container.sh help` for the list.

Health check by hand:

```bash
curl http://localhost:8024/is_alive
# {"status":"alive"}
```

Logs are also on the host at `~/container/logs/`.

## Query translation

Translation is off in the tracked entity configuration. Keep it off for reviewers
until Shape Shifter displays the matched term. For an isolated test deployment
only, add this block under `feature_type` in its mounted `config/entities.yml`:

```yaml
translation:
  source_languages: [sv]
  context: "names of archaeological features and excavation contexts"
  label_hints: true
```

Existing installations retain their mounted configuration during upgrades. Before
enabling translation, replace the `translation` prompt in the mounted
`config/prompts.yml` with the one from the repository's `config/prompts.yml` at
the image's source revision. The old
single-text prompt uses `{text}` and is not compatible with batch translation.
Review local prompt customizations before replacing them. Invalid translation
prompts stop the service at startup when a type enables translation.

Set `LLM_PROVIDER=openai`, `OPENAI_BASE_URL` to the approved OpenAI-compatible
server, `OPENAI_MODEL=default`, and `OPENAI_API_KEY` in the private `.env`.
`default` selects the first listed model; restart the service after changing it.
Swedish and German are supported codes, but do not enable German before its
separate evaluation. Syncing mounted configuration with `--sync-config` replaces
the test opt-in, so review mounted config before restarting.

The deployment user owns `~/container/cache/`, mounted at `/app/cache`; the
container UID and GID must be able to write there. Cached translations are stored
in `/app/cache/translations` and survive service container replacement. Each
cache entry has a persistent `.lock` file for coordination between processes;
do not remove these files while the service is running. Concurrent cache misses
can call the model more than once, but return the first stored terms. The
translation budget defaults to 15 seconds, including label hints and model
discovery and cache access. An unavailable or timed-out LLM returns HTTP 503;
cache timeouts return HTTP 500. Labels still without terms after one retry are
omitted from the batch response.

To disable translation, remove the type's `translation` block and restart.
Clients must also remove their `source_language` mapping because the service no
longer publishes that property.

## Start on host boot

Install and enable the systemd user unit, then enable lingering so the user
service runs without an active login session:

```bash
cd ~/container
make service-install  # copies the unit and reloads the user manager
make service-enable   # loginctl enable-linger + systemctl --user enable --now
```

Check it:

```bash
systemctl --user status sead-authority-service
journalctl --user -u sead-authority-service
```

The unit runs `scripts/container.sh up` in `~/container`, as `make up` does.

## Daily `sead_identity` backup

The backup reads the identity database named by `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*`
in `.env`. Sync the bundle after every upgrade, so that `bin/` holds the current scripts.
After syncing, run as the deployment user:

```bash
cd ~/container
make backup          # one backup now, to check the settings
make backup-enable   # daily at 02:30
```

Backups go to `~/backups/sead_identity/` and are deleted after 30 days, but only
after a newer backup has succeeded. The backup role needs `USAGE` on
`sead_identity` and `SELECT` on its tables. To use another role than the
service's, set `SEAD_IDENTITY_BACKUP_USER` in `.env` and put its password in
`~/.pgpass`. Other settings are listed in `bin/scheduled_identity_backup.sh`.

The host needs `pg_dump` of the same or a newer major version than the database.
Check the runs with `journalctl --user -u sead-identity-backup`.

This daily dump covers only part of the
[backup recommendations](../../docs/SIMS/OPERATIONS.md#backing-up-the-identity-database):
monthly copies, copies on another machine, dumps before changes, restore tries
and failure alerts are left to those who run the deployment. To restore, use
`scripts/restore_identity_schema.sh` from a checkout and follow
[Restoring an older backup](../../docs/SIMS/OPERATIONS.md#restoring-an-older-backup).

## GitHub Actions image publication

The workflow `.github/workflows/build.yml` runs tests and lint, then
builds with Podman and publishes to GHCR:

| Trigger | Environment | Tags |
|---|---|---|
| Push to `staging` | `staging` | `staging` |
| Release on `main` | `production` | the release tag (`vX.Y.Z`) and `latest` |
| Manual `workflow_dispatch` | chosen input | chosen comma-separated tags |

The release path is a `workflow_call` from `.github/workflows/release.yml`, so
the image is built from the exact commit that semantic-release tagged. A push
to `main` that produces no release publishes no image. The workflow must stay
within GitHub's free allowances. Limits checked on 2026-10-11:

- Standard GitHub-hosted runners are free for public repositories; larger
  runners are billed.
- GitHub Free includes 500 MB of Actions artifact storage and 10 GB of cache
  per repository.
- Public GHCR packages are free.

Publish images directly to GHCR, do not store image archives as Actions
artifacts, keep any caches and artifacts within the limits above, and set
retention or cleanup. Recheck the current rules before changing the workflow:

- [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- [Actions limits](https://docs.github.com/en/actions/reference/limits)
- [GitHub Packages billing](https://docs.github.com/en/billing/concepts/product-billing/github-packages)
