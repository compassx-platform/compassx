#!/usr/bin/env bash
set -euo pipefail

TAG="__COMPASSX_TAG__"
REPO="compassx-platform/compassx"
INSTALL_DIR="${COMPASSX_HOME:-${HOME}/compassx}"
PACK_NAME="compassx-${TAG}-quickstart.zip"
PACK_URL="https://github.com/${REPO}/releases/download/${TAG}/${PACK_NAME}"
WAIT_SECONDS=600

fail() {
  echo "$1" >&2
  exit 1
}

need_cmd() {
  command -v "$1" >/dev/null 2>&1
}

if ! need_cmd docker; then
  fail "Docker is not installed. Install Docker Desktop, then rerun this command."
fi

if ! docker info >/dev/null 2>&1; then
  fail "Docker is not running. Start Docker Desktop, wait until it is ready, then rerun this command."
fi

if ! docker compose version >/dev/null 2>&1; then
  fail "Docker Compose v2 is required. Update Docker Desktop, then rerun this command."
fi

TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "${TMP_DIR}"
}
trap cleanup EXIT

echo "Downloading CompassX ${TAG} starter pack..."
if ! curl -fsSL "${PACK_URL}" -o "${TMP_DIR}/${PACK_NAME}"; then
  fail "Could not download ${PACK_NAME} from ${PACK_URL}."
fi

mkdir -p "${INSTALL_DIR}"
if need_cmd unzip; then
  unzip -o "${TMP_DIR}/${PACK_NAME}" -d "${INSTALL_DIR}" >/dev/null
elif need_cmd python3; then
  python3 -m zipfile -e "${TMP_DIR}/${PACK_NAME}" "${INSTALL_DIR}"
else
  fail "unzip or python3 is required to unpack the starter pack."
fi

cd "${INSTALL_DIR}"

echo "Pulling CompassX images..."
if ! docker compose pull; then
  fail "Image pull failed. Check the image tag named above, then rerun this command."
fi

echo "Starting CompassX..."
if ! docker compose up -d --wait --wait-timeout "${WAIT_SECONDS}"; then
  docker compose ps || true
  fail "CompassX did not become healthy within ${WAIT_SECONDS} seconds. Check: docker compose -f ${INSTALL_DIR}/docker-compose.yml logs"
fi

if ! curl -fsS "http://localhost:8000/healthcheck" >/dev/null; then
  fail "Backend health check failed at http://localhost:8000/healthcheck."
fi

if ! curl -fsS "http://localhost:5173" >/dev/null; then
  fail "UI check failed at http://localhost:5173."
fi

echo "CompassX is ready at http://localhost:5173"
echo "Install folder: ${INSTALL_DIR}"
echo "Stop: docker compose -f ${INSTALL_DIR}/docker-compose.yml down"
