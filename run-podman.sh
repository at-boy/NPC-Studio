#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
export STUDIO_HOST=${STUDIO_HOST:-127.0.0.1} STUDIO_PORT=${STUDIO_PORT:-8780}
export LLAMA_URL=${LLAMA_URL:-http://127.0.0.1:18080} OLLAMA_URL=${OLLAMA_URL:-http://127.0.0.1:11435}
export RESET_PASSWORD=0
case "${1:-}" in
  --reset-password) RESET_PASSWORD=1 ;;
  "") ;;
  *) echo "Use --reset-password or no arguments"; exit 1 ;;
esac
folder=${STUDIO_DATA:-"$PWD/data"}
mkdir -p "$folder"
podman build -t localhost/npc-studio -f Containerfile .
exec podman run --name "${STUDIO_NAME:-npc-studio}" --rm --network host --userns keep-id --user "$(id -u):$(id -g)" --cap-drop all --security-opt no-new-privileges -v "$(realpath "$folder"):/data:Z" -e STUDIO_HOST -e STUDIO_PORT -e LLAMA_URL -e OLLAMA_URL -e RESET_PASSWORD localhost/npc-studio
