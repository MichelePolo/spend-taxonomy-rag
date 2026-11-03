#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"
export LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)"
compose=(docker compose --env-file "$root/offline.env" -f "$root/compose.offline.yaml")
fail() { echo "$*" >&2; exit 1; }
engine() {
  command -v docker >/dev/null || fail 'Docker non trovato. Abilitare integrazione WSL2.'
  local platform
  platform="$(docker info --format '{{.OSType}}/{{.Architecture}}')"
  case "$platform" in linux/x86_64|linux/amd64) ;; *) fail "Richiesto Docker Linux x86_64; trovato $platform";; esac
  docker compose version >/dev/null
}
images() {
  local tag expected actual
  while read -r tag expected; do
    actual="$(docker image inspect --format '{{.Id}}' "$tag")" || fail 'Eseguire prima: bash offline.sh install'
    [[ "$actual" == "$expected" ]] || fail "Immagine diversa dal pacchetto: $tag"
  done < IMAGES.txt
}
url() {
  local address
  address="$("${compose[@]}" port api 8000)"
  [[ "$address" =~ ^127\.0\.0\.1:[1-9][0-9]*$ ]] || fail "Porta API non pubblicata: $address"
  echo "Aprire nel browser Windows: http://$address"
}
case "${1:-help}" in
  verify)
    sha256sum --check --quiet SHA256SUMS
    echo 'Integrita del pacchetto verificata.'
    ;;
  install)
    engine
    sha256sum --check --quiet SHA256SUMS
    docker image load --input images.tar.gz
    images
    echo 'Immagini importate. Avvio: bash offline.sh start'
    ;;
  start)
    engine
    images
    [[ -s data/orders.sqlite3 ]] || fail 'Database mancante: ripristinare il pacchetto.'
    [[ -s models/embeddinggemma-2-Q8_0.gguf ]] || fail 'Pesi mancanti: ripristinare il pacchetto.'
    mkdir -p incoming exports
    "${compose[@]}" up -d --no-build --pull never --wait --wait-timeout 240
    url
    ;;
  stop) "${compose[@]}" down ;;
  status) "${compose[@]}" ps ;;
  url) url ;;
  logs) "${compose[@]}" logs --tail 100 ;;
  cli)
    shift
    "${compose[@]}" exec -T api python -m spend_rag.cli "$@"
    ;;
  exec)
    shift
    "${compose[@]}" exec -T api "$@"
    ;;
  *)
    echo 'Uso: bash offline.sh {verify|install|start|stop|status|url|logs|cli ...|exec ...}'
    echo 'Installare una volta sul pacchetto appena estratto. I dati cambiano con l uso.'
    ;;
esac
