# SEAD Authority Service - Operations Guide

Runbook for operators and maintainers of deployed SEAD Authority Service environments. The supported container deployment uses rootless Podman and the bundle in [deployment/container/README.md](../deployment/container/README.md).

---

## Environments

| Environment | Purpose                | Typical image tag                                  |
|-------------|------------------------|----------------------------------------------------|
| Production  | Live service           | `latest`, a version tag, or an approved pinned tag |
| Staging     | Pre-release validation | `staging`                                          |
| Development | Development deployment | `dev`                                              |

Set the environment, source ref, and image tag in the deployment user's `~/container/.env`. When running more than one environment on the same host, use a separate deployment account and a distinct host port for each environment. The default host port is `8024`; the application listens on port `8000` inside the container.

---

## Operational Assumptions and Invariants

- Run the service as a dedicated Linux deployment user with rootless Podman. Do not run the deployment commands as root.
- The container uses `userns_mode: "keep-id"`. Set `SEAD_AUTHORITY_CONTAINER_UID` and `SEAD_AUTHORITY_CONTAINER_GID` to the deployment account's numeric UID and GID so it can read private config files and write logs.
- The deployment account owns `~/container/cache/`; the container user must be able to write there.
- The service serves plain HTTP. Its traffic may leave the host only inside an SSH tunnel; see [Network Access](#network-access).
- The identity module runs inside this service; it does not need a separate deployment.
- PostgreSQL must provide the extensions required by the enabled service features. LLM-backed strategies also need a configured, reachable provider when enabled.

---

## Network Access

The service publishes its port on all host interfaces. Every request except `GET /is_alive` needs a caller token; see [Caller Access](#caller-access). The host firewall is the only network barrier. Stopping `nftables.service`, or accepting the service port or all traffic from a network, exposes the service. Do not bind the port to loopback: the Shape Shifter container cannot reach it there.

Approved paths:

- **Shape Shifter**, on the same host: `http://host.docker.internal:<port>`.
- **SIMS operators**: the read-only script `scripts/sims_operator.py`, on the deployment host with `--port <port>`, or on the operator's computer through an SSH tunnel:

  ```bash
  ssh -N -L 18024:localhost:<port> <user>@<host>      # in another terminal
  python3 scripts/sims_operator.py --port 18024 capabilities
  python3 scripts/sims_operator.py --port 18024 scopes
  python3 scripts/sims_operator.py --port 18024 binding-set <uuid>
  ```

  The script reads the operator's token from `~/.config/sead/sims-operator-token`, or from the file named by `--token-file`.
- **Authors of change requests**: the command `bin/sims-allocate` in `sead_change_control`, on the author's computer through an SSH tunnel. It gets IDs and UUIDs for new rows, and confirms them:

  ```bash
  ssh -N -L 18024:localhost:<port> <user>@<host>      # in another terminal
  export SIMS_PORT=18024
  ```

  The command connects to `127.0.0.1` only. It reads its token from `~/.config/sead/sims-allocate-token`. See [Access To SIMS](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/ACCESS.md#access-to-sims).

No proxy route is approved. Do not add one in NGINX or elsewhere.

### Checks after a routing change

A routing change is any change to the port, published address, firewall, NGINX, DNS names, or the host. After a port change, set the new port in `SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL` and `SHAPE_SHIFTER_SIMS_SERVICE_URL` in the Shape Shifter account's `~/config/backend.env`, and run `make restart` in its `~/container`. Shape Shifter reads these settings only when its container is created. After a deployment that includes one, and after every rollback of one, run and record all three checks below. The deployment is not complete while a test location or client is unavailable.

1. **Outside test.** Run it from a host on the organization network, and from a device outside that network without VPN. The [outside test runbook](OUTSIDE_TEST.md) has ready-to-paste commands for Linux and for Windows 11, which also evaluate the result. The same test in short form:

   ```bash
   PORT=<port>
   for name in authority-service test-authority-service sims; do
     host="$name.sead.se"
     echo "== $host, IPv6 addresses: $(dig +short AAAA "$host" | wc -l)"
     curl -4 -sS -m 10 -o /dev/null -w 'service port %{http_code}\n' "http://$host:$PORT/is_alive"
     for base in "http://$host" "https://$host"; do
       curl -4 -sSk -m 10 -w '\n%{http_code}\n' "$base/is_alive" | tail -c 200
     done
   done
   ```

   The service port must give `000`, which means no response. Any HTTP status there, including 401 or 403, or `{"status":"alive"}` from any request, is a failure, because the service was reached. If ports 80 and 443 do not answer for a name, the location proves nothing about that name; use another one. If a name has an IPv6 address, repeat with `curl -6`. From the organization network, also test the host's internal name on the service port, with `nc -vz -w 10 <internal name> 22` to show that the host can be reached.

2. **Shape Shifter test.** Run it as the Shape Shifter deployment account. It must print three lines starting with `200` and exit with code 0, and the readiness line must contain `"ready":true`. It sends the token that Shape Shifter itself uses:

   ```bash
   podman exec -i <container> python - <<'PY'
   import os
   import sys

   import httpx

   recon = os.environ["SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL"].rstrip("/")
   sims = os.environ["SHAPE_SHIFTER_SIMS_SERVICE_URL"].rstrip("/")
   headers = {"Authorization": "Bearer " + os.environ["SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN"]}
   failed = False
   # Like Shape Shifter, do not follow redirects or use a proxy: either could send the token elsewhere.
   with httpx.Client(headers=headers, timeout=10, follow_redirects=False, trust_env=False) as client:
       for base, path in (
           (recon, "/reconcile"),
           (recon, "/reconcile/readiness?type=site"),
           (sims, "/identity/capabilities"),
       ):
           response = client.get(base + path)
           print(response.status_code, path, response.content[:80])
           failed = failed or response.status_code != 200
   sys.exit(failed)
   PY
   ```

   Remove the leading spaces if you copy from the Markdown source. A 3xx status is a failure: the configured URL redirects, and Shape Shifter does not follow redirects. HTTP 401 means that the token is missing or unknown to the service, and 403 that the caller lacks a grant.

3. **Operator script.** Run the commands above through the tunnel. Each must print JSON and exit with code 0. Omit `binding-set` if no binding set UUID is known.

---

## Caller Access

Each caller has its own token and may use only the operations it was granted. A request without a valid token gets HTTP 401. A request for an operation that the caller was not granted, or for a path that the service does not list, gets HTTP 403. Only `GET /is_alive` works without a token, because the container health check calls it and it returns a fixed status.

| Grant | Operations | `shape-shifter` | `sims-operator-1`, `sims-operator-2` | `sims-allocate-1` |
|---|---|---|---|---|
| `reconciliation` | All routes under `/reconcile`, `/records`, `/suggest`, `/flyout` | Yes | No | No |
| `sims.resolve` | `POST /identity/resolve` | Yes | No | Yes |
| `sims.binding_sets.read` | `GET /identity/binding-sets/{uuid}` | Yes | Yes | No |
| `sims.binding_sets.confirm` | `POST /identity/binding-sets/{uuid}/confirm` | Yes | No | Yes |
| `sims.binding_sets.reject` | `POST /identity/binding-sets/{uuid}/reject` | Yes | No | No |
| `sims.binding_sets.associate` | `POST /identity/binding-sets/{uuid}/change-request` | Yes | No | No |
| `sims.detect_change` | `POST /identity/detect-change` | No | No | No |
| `sims.contracts.register` | `POST /identity/scope-contracts` | Yes | No | No |
| `sims.contracts.read` | `GET /identity/scope-contracts` | No | No | No |
| `sims.capabilities.read` | `GET /identity/capabilities` | Yes | Yes | No |
| `sims.scopes.read` | `GET /identity/scopes` | No | Yes | No |
| `service_info` | `/docs`, `/docs/oauth2-redirect`, `/redoc`, `/openapi.json`, `/whoami` | No | No | No |

A grant applies to all source scopes. Contract registration also needs the separate registration token and a permitted scope prefix; see [Configuration and Secrets](#configuration-and-secrets). A browser cannot send a token, so `/docs` and `/redoc` do not open directly in one.

Callers and grants are listed under `api_access.callers` in the mounted `config.yml`. `~/container/.env` holds the SHA-256 hash of each token, never the token. Each caller has two variables: the current hash, for example `API_TOKEN_SHA256_SHAPE_SHIFTER`, and the next one, `API_TOKEN_SHA256_SHAPE_SHIFTER_NEXT`. A caller whose variables are both empty is refused. A new caller needs only a new entry with its own two variables. The service reads both files when its container starts; run `make restart` after a change.

The service ignores an invalid entry, or all entries that share a name or a hash, and refuses those callers. The startup log then has one warning per entry, with its position and the reason. Without an `api_access` block, every caller is refused.

**Issue a token.** The person who will hold the token generates it, and gives only the printed hash to the service operator:

```bash
(umask 077; mkdir -p ~/.config/sead; openssl rand -hex 32 > ~/.config/sead/sims-operator-token)
printf %s "$(cat ~/.config/sead/sims-operator-token)" | sha256sum
```

This is the file that `scripts/sims_operator.py` reads. For `bin/sims-allocate` in `sead_change_control`, use the file `~/.config/sead/sims-allocate-token` in both commands. For Shape Shifter, follow "Set Up the SIMS Integration" in its operations guide instead; the token goes in its `~/config/backend.env`. Any file or setting that holds a token must have mode `600`. The service operator puts the hash in the caller's first variable and restarts the service.

**Replace a token** without an interruption beyond the restarts:

1. The holder generates a new token and gives its hash to the service operator, but keeps using the old one.
2. The operator puts the new hash in the `_NEXT` variable and restarts the service. Both tokens now work.
3. The holder changes the client to the new token, restarts it if needed, and confirms that it works.
4. The operator moves the new hash to the first variable, empties `_NEXT`, and restarts the service. The old token no longer works.

**Revoke a token:** empty both variables, restart the service, and confirm that a request with the token gets HTTP 401.

Tokens are sent only on the deployment host or inside the SSH tunnel, because the service serves plain HTTP. Never put a token in a URL, a command argument, a ticket, or a log.

The log has a warning for each refused request, with the reason, the caller name if known, the method, the path pattern, and the client address.

---

## Configuration and Secrets

The Compose service reads runtime variables from `~/container/.env`. `make setup` creates this file with mode `0600` if it does not exist. Store database credentials, provider keys, and other secrets in that ignored file, or populate it from the approved host secret store. Do not commit secrets or include unredacted `make config` output in tickets or logs.

| Variable                                                        | Purpose                                                                  |
|-----------------------------------------------------------------|--------------------------------------------------------------------------|
| `CONFIG_FILE`                                                   | Config file path inside the container; normally `/app/config/config.yml` |
| `SEAD_AUTHORITY_ENVIRONMENT`                                    | Deployment environment (`dev`, `staging`, or `production`)               |
| `SEAD_AUTHORITY_IMAGE_TAG`                                      | GHCR image tag pulled and run by this deployment                         |
| `SEAD_AUTHORITY_PORT`                                           | Host port mapped to container port `8000` (default `8024`)               |
| `SEAD_AUTHORITY_CONTAINER_UID` / `SEAD_AUTHORITY_CONTAINER_GID` | Deployment account IDs used by the container process                     |
| `SEAD_AUTHORITY_OPTIONS_DATABASE_*`                             | SEAD database name, host, port, user, and password                       |
| `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*`                    | The same five values for the database that holds `sead_identity`         |
| `API_TOKEN_SHA256_*`                                            | Hashes of the API callers' tokens; see [Caller Access](#caller-access)   |
| `SIMS_CONTRACT_REGISTRATION_TOKEN`                              | Secret shared with Shape Shifter for provider-scope contract registration |
| `LLM_PROVIDER`, `OPENAI_*`, `ANTHROPIC_*`, `OLLAMA_*`           | LLM provider selection and settings                                      |
| `GEONAMES_USERNAME`                                             | GeoNames service account, when used                                      |

The service connects to two databases. Identity requests use the one in `options:identity_database`; reconciliation and record lookups use the one in `options:database`. Both may name the same database. The identity setting is required: the service does not start when its `host`, `port`, `dbname` or `user` is empty or the database cannot be reached, and it never uses the SEAD setting instead. An empty password lets libpq use its password file. The startup log names the identity database, host, port and user. A mounted `config.yml` must contain the `options:identity_database` block.

Shape Shifter can register provider-scope business-key contracts only when both of these are in place. Otherwise
registration is closed, and its change request runs stop before any identity work.

1. `SIMS_CONTRACT_REGISTRATION_TOKEN` in `~/container/.env`, set to a generated secret such as the output of
   `openssl rand -hex 32`. Shape Shifter holds the same value as `SHAPE_SHIFTER_SIMS_CONTRACT_REGISTRATION_TOKEN`;
   SIMS does not read the prefixed name.
2. A `shape-shifter` entry under `identity.contract_registration.callers` in the mounted `config.yml`, with
   `token: "${SIMS_CONTRACT_REGISTRATION_TOKEN}"` and the scope prefix `provider://`. Copy it from `config/config.yml`
   in this repository if the deployed file predates it.

Run `make restart` after changing either one. The full procedure for both services, with a check of what SIMS has
loaded, is under "Set Up the SIMS Integration" in the Shape Shifter operations guide.

The `config/` directory is mounted read-only at `/app/config/`. `config.yml` includes the entity and prompt configuration files, and `identity_policy.yml` supplies the SIMS identity policy read by `/identity/capabilities` and `/identity/resolve`; keep these files together or preserve their configured paths. Compose maps `host.docker.internal` to the host gateway. Use that database hostname when PostgreSQL runs on the deployment host; use the database's normal network hostname when it runs elsewhere.

The repository root `config/` is the only tracked source for `config.yml`,
`entities.yml`, `prompts.yml`, and `identity_policy.yml`. Deployment setup copies
these files when the mounted directory has no managed config files, then
reports missing or changed files without overwriting them. Use
`sync-to-deploy --sync-config` only when the checkout is at the source revision
associated with the image and the mounted files should be replaced. Record any
intentional mounted overrides in `~/container/config/OVERRIDES.md`, including
the file or key, reason, image tag, and source commit. Keep credentials in
`.env`, not in tracked YAML.

---

## Runtime Data Layout

The deployment account owns the runtime at `~/container`:

| Host path                        | Container path      | Purpose                                              |
|----------------------------------|---------------------|------------------------------------------------------|
| `~/container/.env`               | Compose environment | Runtime settings and credentials                     |
| `~/container/config/`            | `/app/config/:ro`   | Application configuration                            |
| `~/container/logs/`              | `/app/logs/:rw`     | Application log files                                |
| `~/container/cache/`             | `/app/cache/:rw`    | Cached query translations                            |
| `~/container/podman-compose.yml` | Compose definition  | Image, environment, mounts, port, and restart policy |

The translation cache survives container replacement. Other service data is stored in PostgreSQL. Database backups are managed by the SEAD database operations team.

---

## Image Build and Publication

Images use the GHCR repository
`ghcr.io/humlab-sead/sead_authority_service:<tag>`. GitHub Actions builds and
publishes staging and release images. Manual development builds use
`deployment/container/Makefile.dev` and `scripts/build.sh` from a developer
checkout; they build from the selected GitHub ref, not uncommitted local
source. Builds target `linux/amd64`.

Run these commands from a developer checkout to create a local development runtime and build or publish a dev image:

```bash
cd deployment/container
make -f Makefile.dev setup
# Edit ~/container-dev/.env with development database and provider settings.
# Set container UID/GID to the developer account's IDs.
make -f Makefile.dev build
podman login ghcr.io -u USERNAME
make -f Makefile.dev push
```

The developer Makefile defaults to the `dev` Git ref and `dev` image tag. It
only builds or publishes tags prefixed with `dev`. The runtime Makefile has no
build or push targets; deployment users only pull published images.

---

## Deployment and Updates

For initial setup or an update, a developer account on the deployment host can
sync runtime files from the checkout root with passwordless `sudo` access to
the deployment account. On first setup, run the sync without `--dry-run` because
the target directory does not exist yet:

```bash
deployment/scripts/sync-to-deploy authority-service.sead.se
```

For an existing deployment, preview the file changes first:

```bash
deployment/scripts/sync-to-deploy authority-service.sead.se --dry-run
deployment/scripts/sync-to-deploy authority-service.sead.se
```

The helper syncs runtime files to the deployment user's `~/container`, removes
obsolete bundle files, and preserves `.env`, `config/`, `logs/`, and `cache/`. On first
sync it creates missing `.env` and seeds the mounted config from the checkout's
root `config/`. Later syncs report config differences and preserve them by
default. Preview config updates with `--dry-run --sync-config`; use
`--sync-config` only to replace the four managed files. The helper installs the
systemd user unit for the default `container` directory and reloads the user
manager when it is running, but does not enable or restart the service or pull
an image. It uses local `sudo` and does not connect over SSH.

After syncing, run these commands as the deployment user. Edit `.env` and
stage the approved environment config before pulling the image:

```bash
cd ~/container
chmod 600 .env
make pull
make config  # Review locally; output can contain credentials.
```

For an isolated directory, pass `--remote-dir container-dev`; the helper skips
the systemd unit install and reload. It preserves that directory's own `.env`,
`config/`, `logs/`, and `cache/` too. On first sync, it creates `.env` with development
defaults from `.env.dev.example`. Pass `DEPLOY_DIR=~/container-dev` to runtime
Makefile commands for this directory, for example:

```bash
make pull DEPLOY_DIR=~/container-dev
```

Install and enable the user service to keep the container running and start it
at host boot:

```bash
make service-install
make service-enable
make healthcheck
make status
```

`make service-enable` enables systemd lingering for the deployment user and
starts `sead-authority-service.service`. The unit and the Makefile targets both
start the container through `scripts/container.sh` in `~/container`.

To deploy a new approved image tag, update `SEAD_AUTHORITY_IMAGE_TAG` in
`~/container/.env`, then pull, restart, and verify:

```bash
make pull
make restart
make healthcheck
make status
```

---

## CI and Release Process

Container image publication runs in two paths:

- Pushes to `staging` publish `ghcr.io/humlab-sead/sead_authority_service:staging`.
- Pushes to `main` run semantic-release (`.github/workflows/release.yml`). When semantic-release creates a release tag, the same run publishes that tag and `latest` from the release commit, for example `:v1.7.0` and `:latest`.

Both paths run the test and lint jobs in `.github/workflows/build.yml` before publishing. They build from the selected GitHub ref and commit, never from the local worktree. The image workflow also supports manual `workflow_dispatch` runs for other tags.

Before merging a staging-to-main promotion, test the staging commit and record
the checks and results on its pull request:

```bash
scripts/workflow/promote.sh main record-validation <pr-number> \
  --commit <tested-commit> \
  --validation "<check and result>"
```

Repeat `--validation` for each single-line result. The command replaces the
Validation section but does not run checks or merge. Add `--dry-run` to preview
the description. If staging changes, test and record the new commit.

The image workflow publishes images only; it does not deploy the service.
Deploy a published tag with the procedure above. Manual development builds use
`deployment/container/Makefile.dev` from the checkout.

---

## Post-Deployment Verification and Logs

The host health check calls `/is_alive` on `SEAD_AUTHORITY_PORT` (default `8024`):

```bash
make healthcheck
curl -fsS http://localhost:8024/is_alive
make status
make logs
```

A healthy response is `{"status":"alive"}`. Application log files are under `~/container/logs/`; `make logs` follows the container's stdout and stderr. Check the systemd user service with `systemctl --user status sead-authority-service` and its unit messages with `journalctl --user -u sead-authority-service`.

No alerting service is configured. Review the application logs and health endpoint during deployment and incident response.

## Reconciliation Readiness and Candidate Verification

`GET /reconcile` returns the OpenRefine manifest; it does not verify that the database-backed match query works. Both requests need a caller with the `reconciliation` grant; the [Shape Shifter test](#checks-after-a-routing-change) sends them. Use `GET /reconcile/readiness?type=site` to run the registered site strategy with a bounded query. An empty result is ready when the query succeeds. A missing or invalid `options:id_base`, database failure, or missing match function returns `ready: false` with a reason.

The site strategy requires `authority.fuzzy_site(text, integer)` and the `authority.site` view. Check the function with `SELECT to_regprocedure('authority.fuzzy_site(text,integer)')`. If it is missing, generate or review the SQL from the current schema source with `make generate-schema`, then deploy the generated [`schema/generated/site.sql`](../schema/generated/site.sql) through the approved database deployment process. Do not edit generated SQL directly.

`POST /reconcile/verify-candidates` performs a read-only existence check against `authority.site`. It accepts full candidate IDs under `options:id_base` and currently supports `site` only when the strategy is registered and SIMS allows `bind_existing`. Results distinguish `exists`, `not_found`, `invalid_candidate`, and `unsupported_type`. A database or pool failure returns HTTP 503; do not treat it as a missing site. This check does not create SIMS identities or bindings and does not adopt an existing SEAD site into SIMS.

### Record selection (browse, details, interactive search, verification)

Phase 1 adds bounded, read-only record selection for any entity marked `reconciliation: simple` in `table_specs`. A type is served only when it has that marked spec, the generated `authority.<type>` and `authority.fuzzy_<type>` objects, and an `options:record_selection:types` entry. The shipped `config/config.yml` lists all 46 simple classifiers and enables all five capabilities for each of them; lookups are reconcilable but are not selectable records, so they are absent from the list. `tests/config/config.yml` keeps the same inventory with every capability off, so a test enables one switch at a time. A type without an `options:record_selection:types` entry is not configured and reports `unsupported_type`; a configured type whose capability switch is absent or `false` is disabled and reports `unsupported_capability`.

A shipped entry that enables a capability for a type which is not a simple classifier fails startup with a configuration error, so adding a type is configuration-only and cannot silently expose an unrelated entity.

| Setting | Meaning |
|---|---|
| `options:record_selection:browse_max_rows` | Maximum rows a complete list may return (default 500). |
| `options:record_selection:browse_max_bytes` | Maximum uncompressed UTF-8 response bytes for a complete list (default 1048576). |
| `options:record_selection:interactive_search_max_results` | Maximum interactive search results (default 50, at most 500). |
| `options:record_selection:types:<type>:search_supported` | Marked interactive search. |
| `options:record_selection:types:<type>:identifier_search_supported` | Details lookup by numeric `target_id`. |
| `options:record_selection:types:<type>:browse_supported` | Complete record list. |
| `options:record_selection:types:<type>:details_supported` | Details lookup by record URI (`id`). |
| `options:record_selection:types:<type>:export_verification_supported` | Ordered candidate verification. |

`GET /records/types` reports the version 1 discovery document and does not read target data. It lists exactly the types configured under `options:record_selection:types`, so a marked classifier without an entry stays out of the document. Unsupported limits are `null`. `GET /records/{type}` returns `{items, completeness: "complete"}` or `409 too_large_to_browse` with no items. `GET /records/{type}/details` accepts exactly one of `id` or `target_id`; a `target_id` that is not a non-negative decimal value returns `422 invalid_request` (`0` is a valid ID), and one outside the PostgreSQL integer range returns `404 record_not_found`. `POST /reconcile` with `X-Record-Selection: interactive` requires one query, an explicit type, non-blank text, and a positive integer `limit`; a limit above the type cap returns `search_limit_exceeded`. Record-selection failures use `{"error": {"code", "message"}}`, and a database or pool failure returns `503 database_unavailable` rather than an empty success.

Interactive search returns literal, case- and accent-insensitive substrings of configured classifier labels alongside fuzzy-ranked candidates. A substring hit is included even when its similarity score is below the normal fuzzy-search threshold. This applies only to interactive record selection; batch reconciliation is unchanged.

`country` is a simple classifier defined in `config/entities.yml` over tracked locations. `authority.country` exposes the `location_type_id = 1` subset of `public.tbl_locations`, and marked search calls `authority.fuzzy_country(text, integer, double precision, double precision)`. It uses the same candidate conversion as the other simple classifiers, so duplicate normalized labels are not marked as matches. `feature_type` uses `authority.feature_type` and `authority.fuzzy_feature_type`. When enabled, `POST /reconcile/verify-candidates` verifies these types with the same typed lookup as details and does not consult SIMS policy; `site` behavior is unchanged.

`authority.country` and `authority.fuzzy_country` are defined in `schema/generated/country.sql` and are included in the deploy bundle. Code and configuration can land first; the `country` routes fail against a database that has not had the rebuilt `schema/authority_schema.sql` applied. Apply the rebuilt bundle as part of that deployment, then enable `country`.

To rebuild only the bundle from files that are already generated, without re-running the generator or deleting `schema/generated/`, run `make generate-schema-bundle` or `./schema/create_schema.sh --bundle-only`. The default `./schema/create_schema.sh` deletes `schema/generated/` and regenerates it before building the bundle, so use `--bundle-only` when the generated files are already current.

Add another simple classifier to discovery by adding only its `options:record_selection:types` entry. The type needs no Python change; its columns, displayed fields, and filters come from its `table_specs` entry. A switch that is absent counts as disabled, so set each capability you want that type to serve to `true`.

Disable one capability for one type by overriding only that switch:

```yaml
options:
  record_selection:
    types:
      feature_type:
        browse_supported: false
```

Changing a capability is configuration-only: set its switch to `false` to disable it for one type, with no code change. Before relying on interactive search for a type on a deployment, measure 100 warm searches per type through the Shape Shifter backend with p95 at most 2000 ms; leave only that capability and type disabled if the measurement fails.

### Reconciliation manifest and schema access

`GET /reconcile` publishes `reconciliation.supportedTypes`, the type IDs that have an implemented matcher. The manifest is built from the strategy registry and does not query the database, so a healthy manifest does not prove that matching works. Verify each type you rely on with a real `POST /reconcile` request.

`extend.property_settings` lists each property with the `entity_types` it serves. A supported type with no property entries, such as `feature_type`, is valid and matches by label only.

Query translation remains disabled in tracked entity configuration until
Shape Shifter displays the matched term to reviewers. The [deployment
instructions](../deployment/container/README.md#query-translation) describe a
Swedish-only `feature_type` opt-in for an isolated test instance. Translation
uses the `openai` provider and a 15-second default budget. An unavailable or
timed-out LLM returns HTTP 503; queries still missing terms after one retry are
omitted. To disable it, remove the type's translation setting and restart; clients
must also remove their `source_language` mapping.

`schema/sql/grants.sql` gives every database role `USAGE` on `authority`, `SELECT` on its tables and views, and `EXECUTE` on its routines. It also gives every role `USAGE` on `public`, which a database built from empty does not have. The generator writes it after the schema objects, because the schema is recreated on deployment. Check the deployed privileges as the service role named by `SEAD_AUTHORITY_OPTIONS_DATABASE_USER`:

```sql
select has_schema_privilege(current_user, 'authority', 'usage');
select has_schema_privilege(current_user, 'public', 'usage');
select has_function_privilege(current_user, 'authority.fuzzy_feature_type(text,integer)', 'execute');
select has_function_privilege(current_user, 'authority.fuzzy_country(text,integer,double precision,double precision)', 'execute');
select has_table_privilege(current_user, 'authority.feature_type', 'select');
select has_table_privilege(current_user, 'authority.location', 'select');
```

A `false` result or `permission denied for schema authority` means the grants are missing. Regenerate and redeploy the schema through the approved database process.

`authority.fuzzy_location` is `SECURITY INVOKER` and also reads `public.tbl_location_types` to filter by location type. A role that has only the `authority` grants can execute the function but receives `permission denied for table tbl_location_types`. Grant `SELECT` on that table through the database's normal role policy; `schema/sql/grants.sql` grants no access to `public` tables. `authority.fuzzy_feature_type` and `authority.fuzzy_country` read only `authority` objects.

### Classifier schema, configuration, and code release order

Classifier reconciliation ships as three separately released inputs. Apply them in this order:

1. Schema: deploy the generated `schema/generated/<key>.sql` files for the classifier types you enable. Each file creates or replaces `authority.<key>` and `authority.fuzzy_<key>`. The marked fuzzy functions also return an internal `label_ambiguous` column, which reports whether another eligible row shares the same normalized label. The current application requires that column and fails candidate conversion with a classifier schema error when a fuzzy row does not carry it, so a function from an earlier release is not compatible with this image. Each file drops the function before recreating it, so the changed return type installs safely, including a repeat install.
2. Mounted configuration: when a deployment mounts its own `config/`, update `entities.yml`, `config.yml`, and `identity_policy.yml` to match the application defaults. The classifier and lookup entries, the `reconciliation: simple` or `reconciliation: lookup` marker, `scope_columns`, `description_match_weight`, and `options:reconciliation` thresholds must agree with `config/`. The identity policy file must be present because `/identity/capabilities` and `/identity/resolve` read it.
3. Application code: deploy the image that registers the configured reconciliation types from the marked `table_specs` entries.

The service fails startup with a named classifier configuration error when a registered key has no marked `table_specs` entry, when a reconciliation threshold is missing or outside `0 < value <= 1`, when a declared scope column does not resolve to exactly one configured parent label, or when a `lookup` entry declares a nonzero `description_match_weight`. Deploy the schema and the mounted configuration before the image so a new image does not fail at startup.

### Scoped context and lookup release order

Entities with `scope_columns` gain a `p_context` argument and two extra result columns (`context`, `context_match`). The previous four-argument call still works because every added argument has a default, so an older image can run against the new functions. The new image requires the regenerated files for the scoped types it serves and for the `lookup` types it registers; a function from an earlier release does not return the context columns.

The deployment operator must confirm that the mounted `config/entities.yml` on the target host carries the same marked entries as the repository before enabling scoped or lookup types. `make -C deployment/container setup` initializes a fresh directory from `config/` but preserves an existing mounted file, so a stale mount is not replaced by a normal setup run. Compare the marked specifications, or run `make setup SYNC_CONFIG=true` when replacement is intended.

`context_match` is returned only when the request supplies a `context` property. It is `true` for candidates found inside the supplied parent context and `false` for the unfiltered fallback suggestions. It is not returned for requests without a context property, and a fallback candidate never sets `match`.

A supplied context must equal a whole parent label, or the whole joined context when an entity has several parents. The comparison is normalized for case and accents but not for partial words, so `age` does not select a parent labelled `Storage` and `empera` does not select `Tempera`. When an entity has several parents, supplying one parent label still selects its rows, for example `Tempera` selects a `Length / Tempera` context. A partial match cannot produce `context_match: true` and cannot auto-match.

`label_ambiguous` is internal. It is not returned to OpenRefine, it is not a candidate property, and it does not change `label`, `label_sim`, or `name_sim`. It only clears the automatic `match` flag when the row limit hides an eligible row with the same normalized label.

Roll back schema and image together. The previous image does not read the column, but the current image cannot run against a function that omits it. Returning to an earlier image is safe with either schema version; moving forward again requires the schema that includes `label_ambiguous`.

Reconciliation results do not depend on any `pg_trgm.*` database setting. The generated functions compare against `p_label_threshold` and `p_description_threshold`, which carry `options:reconciliation:label_threshold` and `options:reconciliation:description_threshold`. Changing `pg_trgm.similarity_threshold`, `pg_trgm.word_similarity_threshold`, or `pg_trgm.strict_word_similarity_threshold` does not change which candidates are returned or which candidate is marked `match`.

Only `rdb_code` scores description text (`description_match_weight: 0.15`). Every other classifier returns its description without scoring it. Before you enable a weight for another classifier, run the population check from the design proposal against `authority.<key>` and record the result.

---

## Rollback

Decide first whether you can roll back. The earlier release must have [caller authentication](#caller-access) and must have been tested in staging with the current configuration. A release without caller authentication accepts requests from anyone who can reach the port, so never use one.

**If there is no such release,** do not roll back. Stop the service with `make down` and deploy a fix as a new release.

**If there is one,** set `SEAD_AUTHORITY_IMAGE_TAG` in `~/container/.env` to its tag, then pull and restart it:

```bash
make pull
make restart
make healthcheck
```

Keep the service private during a rollback:

- Keep the port, the firewall, the `api_access` block, and the `API_TOKEN_SHA256_*` and `SIMS_CONTRACT_REGISTRATION_TOKEN` settings unchanged. If the rollback reverses a port change, restore the earlier port in `.env` and in the Shape Shifter service addresses, then restart Shape Shifter.
- If the rollback changes routing, repeat the [checks after a routing change](#checks-after-a-routing-change). If the service can be reached from outside, run `make down` first and investigate afterwards.

If the health check fails, review `make logs` and the systemd user journal before choosing another image. Keep the previous known-good tag available in GHCR until the new deployment is verified.

---

## Backup and Recovery

The service stores application data in PostgreSQL; the database operations team owns database backup and recovery. Back up the runtime `config/` and `.env` files through the host's approved backup process. The `.env` file contains credentials and must remain protected during backup and restore. Reapply the deployment user's ownership and restrictive permissions before restarting the service.

The identity database, which holds the `sead_identity` schema, contains issued IDs and bindings that cannot be regenerated. The `authority` schema can be recreated from SEAD data. See the [SIMS Operations Guide](SIMS/OPERATIONS.md#backing-up-the-identity-database) for backup recommendations, [restore steps](SIMS/OPERATIONS.md#restoring-an-older-backup) and how to copy the database.

---

## References

- [deployment/container/README.md](../deployment/container/README.md) — Podman setup, image build, lifecycle, and systemd user service
- [deployment/scripts/sync-to-deploy](../deployment/scripts/sync-to-deploy) — sync the bundle from a development checkout on the deployment host
- [deployment/container/Makefile](../deployment/container/Makefile) — supported deployment commands
- [deployment/container/Makefile.dev](../deployment/container/Makefile.dev) — developer image build and publication commands
- [deployment/container/podman-compose.yml](../deployment/container/podman-compose.yml) — runtime image, mounts, port, and host-gateway mapping
- [deployment/container/service/sead-authority-service.service](../deployment/container/service/sead-authority-service.service) — systemd user unit
- [deployment/container/scripts/build.sh](../deployment/container/scripts/build.sh) — image build helper used by CI and the developer Makefile
- [.github/workflows/build.yml](../.github/workflows/build.yml) — Podman image build and GHCR publication workflow
- [.github/workflows/release.yml](../.github/workflows/release.yml) — source release workflow
