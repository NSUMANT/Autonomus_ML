#!/usr/bin/env bash
set -euo pipefail

PORT=8000
API_URL="http://127.0.0.1:${PORT}/"
DOCS_URL="${API_URL}docs"
READY_URL="${API_URL}health/ready"
WAIT_SECONDS=60
START_BACKEND=0
LAN_ONLY=0
ADB_BIN="${ADB:-}"
requested_serials=()

usage() {
  cat <<'USAGE'
Verify backend readiness and configure Android ADB reverse forwarding.

Usage: scripts/setup_android_debug.sh [--start-backend] [--lan-only] [--serial SERIAL ...] [--wait-seconds N]

  --start-backend     Start only Compose db, mlflow, and api if needed.
  --lan-only          Verify the backend and print the current LAN URL; do not require a connected device.
  --serial SERIAL     Configure only this authorized ADB device (repeatable).
  --wait-seconds N    Bounded readiness wait, 2-300 seconds (default 60).

Default debug URL: http://127.0.0.1:8000/
This script does not stop processes, remove containers/volumes, or change firewall settings.
USAGE
}
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
note() { printf '%s\n' "$*"; }

while (($#)); do
  case "$1" in
    --start-backend) START_BACKEND=1; shift ;;
    --lan-only) LAN_ONLY=1; shift ;;
    -s|--serial)
      (($# >= 2)) || fail "Missing serial after $1."
      requested_serials+=("$2"); shift 2 ;;
    --wait-seconds)
      (($# >= 2)) || fail "Missing value after --wait-seconds."
      [[ "$2" =~ ^[0-9]+$ ]] || fail "--wait-seconds must be an integer."
      WAIT_SECONDS=$((10#$2))
      ((WAIT_SECONDS >= 2 && WAIT_SECONDS <= 300)) || fail "--wait-seconds must be between 2 and 300."
      shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; fail "Unknown option: $1" ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"
[[ -f "$PROJECT_ROOT/compose.yaml" ]] || fail "compose.yaml was not found in $PROJECT_ROOT"

if ((LAN_ONLY == 0)) && { [[ -z "$ADB_BIN" ]] || ! command -v "$ADB_BIN" >/dev/null 2>&1; }; then
  ADB_BIN=""
  for candidate in "${ANDROID_SDK_ROOT:-}/platform-tools/adb" "${ANDROID_HOME:-}/platform-tools/adb" "$HOME/Library/Android/sdk/platform-tools/adb" "$HOME/Android/Sdk/platform-tools/adb" /opt/homebrew/bin/adb /usr/local/bin/adb; do
    if [[ -n "$candidate" && -x "$candidate" ]]; then ADB_BIN="$candidate"; break; fi
  done
fi
if ((LAN_ONLY == 0)); then
  [[ -n "$ADB_BIN" ]] || fail "ADB was not found in PATH or Android SDK locations. Install Platform Tools or set ADB=/path/to/adb."
fi
command -v curl >/dev/null 2>&1 || fail "curl is required for backend checks."

COMPOSE=(docker compose)
if [[ -f "$PROJECT_ROOT/backend/.env" ]]; then COMPOSE+=(--env-file "$PROJECT_ROOT/backend/.env"); fi
DOCKER_READY=0
if command -v docker >/dev/null 2>&1 && docker info --format '{{.ServerVersion}}' >/dev/null 2>&1; then
  DOCKER_READY=1
  compose_services="$("${COMPOSE[@]}" config --services 2>&1)" || fail "Compose configuration invalid: $compose_services"
  for service in db mlflow api; do
    grep -Fxq "$service" <<< "$compose_services" || fail "Required Compose service '$service' is missing."
  done
  services_state="$("${COMPOSE[@]}" ps --format '{{.Service}}|{{.Health}}|{{.State}}' api db mlflow 2>&1)" || fail "Could not inspect Compose services: $services_state"
  all_healthy=1
  for service in db mlflow api; do grep -Fqx "$service|healthy|running" <<< "$services_state" || all_healthy=0; done
  if ((all_healthy == 0)) && ((START_BACKEND == 1)); then
    note "Starting required backend services (db, mlflow, api)..."
    "${COMPOSE[@]}" up -d db mlflow api || fail "Compose could not start the backend services. Inspect: docker compose logs --tail=100 db mlflow api"
  elif ((all_healthy == 0)); then
    note "Compose service status is not healthy yet:"
    note "$services_state"
    note "Run scripts/setup_android_debug.sh --start-backend to start required services."
  fi
else
  ((START_BACKEND == 0)) || fail "Docker Desktop/Engine is not running. Start Docker and rerun."
  note "Docker engine unavailable; checking for an already-running host FastAPI backend."
fi

# Bound all readiness retries. A successful health response is required before setup is reported ready.
deadline=$((SECONDS + WAIT_SECONDS))
root_status=""
docs_status=""
ready_status=""
root_body=""
ready_body=""
compose_healthy=1
while ((SECONDS <= deadline)); do
  root_response="$(curl -sS --connect-timeout 2 --max-time 4 -w '\n%{http_code}' "$API_URL" 2>/dev/null || true)"
  root_status="${root_response##*$'\n'}"
  root_body="${root_response%$'\n'*}"
  docs_status="$(curl -sS -o /dev/null -w '%{http_code}' --connect-timeout 2 --max-time 4 "$DOCS_URL" 2>/dev/null || true)"
  ready_response="$(curl -sS --connect-timeout 2 --max-time 4 -w '\n%{http_code}' "$READY_URL" 2>/dev/null || true)"
  ready_status="${ready_response##*$'\n'}"
  ready_body="${ready_response%$'\n'*}"
  compose_healthy=1
  if ((DOCKER_READY == 1)); then
    services_state="$("${COMPOSE[@]}" ps --format '{{.Service}}|{{.Health}}|{{.State}}' api db mlflow 2>&1 || true)"
    for service in db mlflow api; do grep -Fqx "$service|healthy|running" <<< "$services_state" || compose_healthy=0; done
  fi
  if [[ "$root_status" == 200 && "$docs_status" == 200 && "$root_body" == *"Autonomous ML Engineer API is running!"* && "$ready_status" == 200 && "$ready_body" == *'"service":"autonomousml-api"'* && "$ready_body" == *'"database":"available"'* ]] && ((compose_healthy == 1)); then break; fi
  sleep 2
done
[[ "$root_status" == 200 && "$root_body" == *"Autonomous ML Engineer API is running!"* ]] || fail "FastAPI root health response was not verified at $API_URL (last HTTP status: ${root_status:-no response}). Use --start-backend or inspect API logs."
[[ "$docs_status" == 200 ]] || fail "FastAPI docs did not return HTTP 200 at $DOCS_URL (last status: ${docs_status:-no response}). Inspect API startup logs."
[[ "$ready_status" == 200 && "$ready_body" == *'"service":"autonomousml-api"'* && "$ready_body" == *'"database":"available"'* ]] || fail "AutonomousML readiness was not verified at $READY_URL (last HTTP status: ${ready_status:-no response}; body: ${ready_body:-empty}). Check the API and database health."
((compose_healthy == 1)) || fail "Compose services did not all become healthy within ${WAIT_SECONDS}s:\n$services_state\nInspect: docker compose logs --tail=100 db mlflow api"
note "Host API ready: root HTTP $root_status; docs HTTP $docs_status."

if ((DOCKER_READY == 1)); then
  services_state="$("${COMPOSE[@]}" ps --format '{{.Service}}|{{.Health}}|{{.State}}' api db mlflow 2>&1)" || fail "Could not verify service health: $services_state"
  for service in db mlflow api; do
    grep -Fqx "$service|healthy|running" <<< "$services_state" || fail "Compose service '$service' is not healthy/running:\n$services_state\nInspect: docker compose logs --tail=100 $service"
  done
  published_port="$("${COMPOSE[@]}" port api 8000 2>&1)" || fail "Could not inspect host port mapping: $published_port"
  grep -Fq ':8000' <<< "$published_port" || fail "API host port 8000 is not published: $published_port"
  note "Docker services healthy (api/db/mlflow); API published on $published_port."
fi

detect_lan_ip() {
  if [[ "$(uname -s)" == Darwin* ]] && command -v route >/dev/null 2>&1 && command -v ipconfig >/dev/null 2>&1; then
    local interface
    interface="$(route -n get default 2>/dev/null | awk '/interface:/{print $2; exit}')"
    [[ -z "$interface" ]] || ipconfig getifaddr "$interface" 2>/dev/null || true
  elif command -v ip >/dev/null 2>&1; then
    ip route get 1.1.1.1 2>/dev/null | awk '{for (i=1;i<=NF;i++) if ($i=="src") {print $(i+1); exit}}'
  fi
}
LAN_IP="$(detect_lan_ip | head -n 1)"
if [[ -n "$LAN_IP" ]]; then
  note "Local Wi-Fi mode (same trusted network): http://${LAN_IP}:${PORT}/"
  note "Configure this URL in the Android Account > Developer connection settings. The Mac IP may change between networks."
else
  note "Local LAN address could not be detected; check the Mac's active network interface."
fi
if ((LAN_ONLY == 1)); then
  note "LAN connectivity setup verified; no ADB device was required."
  exit 0
fi

device_listing="$("$ADB_BIN" devices -l 2>&1)" || fail "ADB could not list devices. Check ADB server and authorization:\n$device_listing"
note "$device_listing"
online_serials=()
unauthorized_serials=()
offline_serials=()
while read -r serial state _; do
  [[ -z "${serial:-}" || "$serial" == List ]] && continue
  case "$state" in
    device) online_serials+=("$serial") ;;
    unauthorized) unauthorized_serials+=("$serial") ;;
    offline) offline_serials+=("$serial") ;;
  esac
done <<< "$device_listing"
if ((${#unauthorized_serials[@]})); then note "Unauthorized device(s): ${unauthorized_serials[*]} — unlock each device and accept the USB debugging prompt."; fi
if ((${#offline_serials[@]})); then note "Offline device(s): ${offline_serials[*]} — reconnect USB or restart ADB for that device."; fi
selected_serials=()
if ((${#requested_serials[@]})); then
  for requested in "${requested_serials[@]}"; do
    found=0
    for serial in "${online_serials[@]}"; do [[ "$serial" == "$requested" ]] && { selected_serials+=("$serial"); found=1; break; }; done
    ((found == 1)) || fail "Requested device '$requested' is not authorized and online. Check adb devices -l and accept its USB authorization prompt."
  done
else
  selected_serials=("${online_serials[@]}")
fi
if ((${#selected_serials[@]} == 0)); then
  fail "No authorized Android device/emulator is online. Connect and authorize a device, then rerun."
fi

for serial in "${selected_serials[@]}"; do
  device_type="physical device"
  emulator_prop="$("$ADB_BIN" -s "$serial" shell getprop ro.kernel.qemu 2>/dev/null | tr -d '\r' || true)"
  [[ "$serial" == emulator-* || "$emulator_prop" == 1 ]] && device_type="emulator"
  "$ADB_BIN" -s "$serial" reverse "tcp:$PORT" "tcp:$PORT" || fail "Could not configure forwarding for $serial ($device_type). Reconnect USB and retry."
  mapping="$("$ADB_BIN" -s "$serial" reverse --list 2>&1)" || fail "Could not verify reverse mappings for $serial: $mapping"
  grep -Eq "tcp:$PORT[[:space:]]+tcp:$PORT" <<< "$mapping" || fail "Reverse mapping missing for $serial:\n$mapping"
  "$ADB_BIN" -s "$serial" shell toybox nc -z -w 3 127.0.0.1 "$PORT" >/dev/null 2>&1 || fail "ADB mapping exists for $serial, but the device TCP probe failed. Check host API port $PORT."
  note "Device $serial ($device_type): reverse tcp:$PORT -> tcp:$PORT verified; device TCP probe passed."
done

note "CONNECTIVITY READY: $API_URL returned HTTP 200 and every selected device reaches the forwarded port."
note "Use Android Studio run configuration 'app (with backend setup)' or rerun this script after reconnect/reboot."
