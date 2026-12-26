#!/usr/bin/env bash
# Control the SEAD Authority Service container and its systemd user service.
#
# Usage: container.sh <action> [service-action]
#
# One entry point for every container lifecycle action and systemd service
# action, so the command behind each action is defined in one place. The Makefile
# lifecycle and service targets call this script, and the systemd unit starts the
# container through its up action and stops it through its down action.
#
# The runtime directory is the one above this script (~/container for the
# deployment user). It holds podman-compose.yml, .env, config/ and logs/. Set
# DEPLOY_DIR to control another one.
set -euo pipefail

SCRIPT_DIR="$(
  CDPATH=''
  cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd
)"

# podman-compose labels each container with the physical path of the directory
# that holds the compose file, so resolve symlinks the same way for 'status'.
DEPLOY_DIR="${DEPLOY_DIR:-$SCRIPT_DIR/..}"
if [ -d "$DEPLOY_DIR" ]; then
  DEPLOY_DIR="$(CDPATH='' cd -- "$DEPLOY_DIR" && pwd -P)"
fi

# The image and service names must match podman-compose.yml.
IMAGE_REF="ghcr.io/humlab-sead/sead_authority_service"
COMPOSE_SERVICE="sead-authority-service"
CONFIG_FILES=(config.yml entities.yml prompts.yml identity_policy.yml)

compose=(podman-compose -f podman-compose.yml)

usage() {
  cat <<EOF
Usage: $(basename -- "${BASH_SOURCE[0]}") <action> [service-action]

Actions:
  up               Start the container (pulls the image first if it is not present)
  down             Stop and remove the container
  restart          Stop the container, then start it again
  logs             Follow the container log
  status           Show container status and health
  config           Print the compose file with the deployment settings filled in
  service ACTION   Control the systemd user service (see 'service help')
  help             Show this help

Environment:
  DEPLOY_DIR                runtime directory (default: the directory above this script)
  SEAD_AUTHORITY_IMAGE_TAG  image tag to run (default: from .env, then latest)
  SEAD_AUTHORITY_PORT       published host port (default: from .env, then 8024)

Examples:
  scripts/container.sh up
  scripts/container.sh status
  SEAD_AUTHORITY_IMAGE_TAG=staging scripts/container.sh restart
  DEPLOY_DIR=~/container-dev scripts/container.sh logs
EOF
}

# Print the value of a setting: the environment first, then .env, then the given
# default. podman-compose fills in the compose file in the same order. .env is
# searched, never sourced, because placeholders such as
# OPENAI_API_KEY=<your-openai-api-key> are not valid shell.
setting() {
  local key="$1" default="$2" value=""
  if [ -n "${!key+set}" ]; then
    value="${!key}"
  else
    value="$(sed -n "s/^[[:space:]]*${key}=//p" "$DEPLOY_DIR/.env" | tail -n 1)"
    value="${value%$'\r'}"
    value="${value%\"}"
    value="${value#\"}"
    value="${value%\'}"
    value="${value#\'}"
  fi
  printf '%s' "${value:-$default}"
}

# Move to the runtime directory before any container action. The .env check
# matters for 'down' too: compose names the project after the directory, so a
# checkout's deployment/container/ would otherwise act on the containers started
# from ~/container.
enter_deploy_dir() {
  if [ ! -f "$DEPLOY_DIR/.env" ] || [ ! -f "$DEPLOY_DIR/podman-compose.yml" ]; then
    echo "error: $DEPLOY_DIR is not a runtime directory (.env or podman-compose.yml is missing)." >&2
    echo "       Run 'make setup' first, or set DEPLOY_DIR to the runtime directory." >&2
    exit 1
  fi
  cd "$DEPLOY_DIR"
}

# Confirm the inputs the compose file mounts, so a missing one is named here
# instead of surfacing as a podman or application error, and pull the image if it
# is not present.
check_deployment() {
  local config_file image

  for config_file in "${CONFIG_FILES[@]}"; do
    if [ ! -f "$DEPLOY_DIR/config/$config_file" ]; then
      echo "error: configuration file is missing: $DEPLOY_DIR/config/$config_file" >&2
      echo "       Run 'make setup' on a new directory, or sync the file from the checkout's config/." >&2
      exit 1
    fi
  done

  if [ ! -d "$DEPLOY_DIR/logs" ]; then
    echo "error: log directory is missing: $DEPLOY_DIR/logs" >&2
    echo "       Run 'make setup' to create it." >&2
    exit 1
  fi

  image="$IMAGE_REF:$(setting SEAD_AUTHORITY_IMAGE_TAG latest)"
  if ! podman image exists "$image" && ! podman pull "$image"; then
    echo "error: image $image is not present and could not be pulled." >&2
    echo "       Check SEAD_AUTHORITY_IMAGE_TAG, or build it from a checkout with 'make -f Makefile.dev build'." >&2
    exit 1
  fi
}

up() {
  enter_deploy_dir
  check_deployment
  echo "Starting container..."
  "${compose[@]}" up -d
  echo "Container started"
  echo ""
  echo "Access the service at:"
  echo "  http://localhost:$(setting SEAD_AUTHORITY_PORT 8024)"
  echo ""
  echo "View logs:    make logs"
  echo "Check health: make healthcheck"
}

down() {
  enter_deploy_dir
  echo "Stopping container..."
  "${compose[@]}" down
  echo "Container stopped"
}

restart() {
  # Check and pull before stopping, so a failure leaves the running container up.
  enter_deploy_dir
  check_deployment
  down
  up
}

config() {
  enter_deploy_dir
  "${compose[@]}" config
}

logs() {
  enter_deploy_dir
  # exec so Ctrl-C reaches podman-compose instead of the dispatcher.
  exec "${compose[@]}" logs -f
}

status() {
  local name template

  enter_deploy_dir
  # Compose names the container after the directory, so look it up by the labels
  # that record which directory and service it was started from.
  name="$(podman ps --all --format '{{.Names}}' \
    --filter "label=com.docker.compose.project.working_dir=$DEPLOY_DIR" \
    --filter "label=com.docker.compose.service=$COMPOSE_SERVICE")"

  if [ -z "$name" ]; then
    echo "No $COMPOSE_SERVICE container has been started from $DEPLOY_DIR." >&2
    return 1
  fi

  template=$(cat <<'EOF'
{{printf "%-12s %s\n" "Container" .Name -}}
{{printf "%-12s %s\n" "Image" .ImageName -}}
{{- with .Config.Labels -}}
    {{- with index . "org.opencontainers.image.revision" -}}
        {{- printf "%-12s %s\n" "Commit" . -}}
    {{- end -}}
{{- end -}}
{{printf "%-12s %s\n" "State" .State.Status -}}

{{- $state := .State -}}
{{- $health := "no healthcheck" -}}
{{- with .Config.Healthcheck -}}
    {{- if and .Test (ne (index .Test 0) "NONE") -}}
        {{- $health = "no result yet" -}}
        {{- with $state.Healthcheck -}}
            {{- if .Status -}}
                {{- $health = .Status -}}
                {{- if gt .FailingStreak 0 -}}
                    {{- $health = printf "%s (%d consecutive failures)" .Status .FailingStreak -}}
                {{- end -}}
            {{- end -}}
        {{- end -}}
        {{- if ne $state.Status "running" -}}
            {{- $health = "inactive" -}}
        {{- end -}}
    {{- end -}}
{{- end -}}
{{printf "%-12s %s\n" "Health" $health -}}

{{- with .State -}}
    {{- if not .StartedAt.IsZero -}}
        {{- printf "%-12s %s\n" "Started" (.StartedAt.Format "2006-01-02 15:04:05 MST") -}}
    {{- end -}}
    {{- if and (not .Running) (not .FinishedAt.IsZero) -}}
        {{- printf "%-12s %s\n" "Finished" (.FinishedAt.Format "2006-01-02 15:04:05 MST") -}}
        {{- printf "%-12s %d" "Exit code" .ExitCode -}}
        {{- if .OOMKilled }} (OOM-killed){{ end -}}
        {{- "\n" -}}
    {{- end -}}
    {{- with .Error -}}
        {{- printf "%-12s %s\n" "Error" . -}}
    {{- end -}}
{{- end -}}
{{printf "%-12s %d\n" "Restarts" .RestartCount -}}

{{- $label := "Published" -}}
{{- range $port, $bindings := .NetworkSettings.Ports -}}
    {{- range $bindings -}}
        {{- $host := "all interfaces" -}}
        {{- if .HostIP -}}{{- $host = .HostIP -}}{{- end -}}
        {{- printf "%-12s %s → %s (%s)\n" $label .HostPort $port $host -}}
        {{- $label = "" -}}
    {{- end -}}
{{- end -}}
{{- if $label -}}
    {{- printf "%-12s %s" $label "none" -}}
{{- end -}}
EOF
  )

  podman container inspect --format "$template" -- "$name"
}

# ---------------------------------------------------------------------------
# systemd user service
# ---------------------------------------------------------------------------
# One entry point for every systemd action, so the unit name and the command
# behind each action live with the container actions. The unit itself starts the
# container through container.sh up and stops it through container.sh down.
# Service actions never invoke Podman or podman-compose.

SERVICE_NAME="${SERVICE_NAME:-sead-authority-service}"
# The developer unit is kept in service-dev/ (see Makefile.dev).
case "$SERVICE_NAME" in
*-dev) SERVICE_UNIT_FILE="${SERVICE_UNIT_FILE:-$DEPLOY_DIR/service-dev/$SERVICE_NAME.service}" ;;
*) SERVICE_UNIT_FILE="${SERVICE_UNIT_FILE:-$DEPLOY_DIR/service/$SERVICE_NAME.service}" ;;
esac
USER_UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

service_usage() {
  cat <<EOF
Usage: $(basename -- "${BASH_SOURCE[0]}") service <action>

Actions:
  install   Copy the unit file into the systemd user unit directory and
            reload systemd
  enable    Start the service now and at boot (enables lingering)
  disable   Stop starting the service at boot
  start     Start the service
  stop      Stop the service
  restart   Restart the service
  status    Show the service status
  logs      Follow the service log
  help      Show this help

Environment:
  SERVICE_NAME       systemd unit name (default: sead-authority-service)
  SERVICE_UNIT_FILE  unit file to install (default: service/<SERVICE_NAME>.service,
                     or service-dev/ for a name ending in -dev)

Examples:
  scripts/container.sh service install
  scripts/container.sh service status
  SERVICE_NAME=sead-authority-service-dev scripts/container.sh service restart
EOF
}

# Copy the unit file into the user unit directory and make systemd read it.
service_install_unit() {
  if [ ! -f "$SERVICE_UNIT_FILE" ]; then
    echo "error: $SERVICE_UNIT_FILE not found" >&2
    exit 1
  fi
  mkdir -p "$USER_UNIT_DIR"
  cp "$SERVICE_UNIT_FILE" "$USER_UNIT_DIR/"
  systemctl --user daemon-reload
  echo "✓ Installed $SERVICE_NAME.service. Run 'make service-enable' to start it at boot."
}

# Dispatch one service action. Called as 'container.sh service <action>'.
service() {
  case "${1:-}" in
  install)
    service_install_unit
    ;;
  enable)
    # Without lingering, a user service stops at logout and does not start at boot.
    loginctl enable-linger "$(id -un)"
    systemctl --user enable --now "$SERVICE_NAME"
    echo "✓ Enabled $SERVICE_NAME.service with lingering. Check: systemctl --user status $SERVICE_NAME"
    ;;
  disable)
    systemctl --user disable "$SERVICE_NAME"
    echo "✓ Service disabled"
    ;;
  start)
    systemctl --user start "$SERVICE_NAME"
    echo "✓ Service started"
    ;;
  stop)
    systemctl --user stop "$SERVICE_NAME"
    echo "✓ Service stopped"
    ;;
  restart)
    systemctl --user restart "$SERVICE_NAME"
    echo "✓ Service restarted"
    ;;
  status)
    systemctl --user status "$SERVICE_NAME"
    ;;
  logs)
    # exec so Ctrl-C reaches journalctl instead of the dispatcher.
    exec journalctl --user -u "$SERVICE_NAME" -f
    ;;
  help | -h | --help)
    service_usage
    ;;
  '')
    service_usage >&2
    exit 64
    ;;
  *)
    echo "error: unknown service action '$1'" >&2
    service_usage >&2
    exit 64
    ;;
  esac
}

action="${1:-}"
case "$action" in
up)
  up
  ;;
down)
  down
  ;;
restart)
  restart
  ;;
logs)
  logs
  ;;
status)
  status
  ;;
config)
  config
  ;;
service)
  service "${2:-}"
  ;;
help | -h | --help)
  usage
  ;;
'')
  usage >&2
  exit 64
  ;;
*)
  echo "error: unknown action '$action'" >&2
  usage >&2
  exit 64
  ;;
esac
