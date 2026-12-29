#!/usr/bin/env bash
# Actualiza CEPREMIX en el servidor Docker con lo último de GitHub.
#   bash repo/deploy/servidor/actualizar.sh           -> actualizar
#   bash repo/deploy/servidor/actualizar.sh correo    -> configurar el Gmail que envía los códigos
#   bash repo/deploy/servidor/actualizar.sh cloudflare -> que los códigos los mande Cloudflare Access
#   bash repo/deploy/servidor/actualizar.sh volver    -> volver a la versión anterior
# Carpeta esperada (BASE): docker-compose.yml, app/, data/ y repo/ (clon de GitHub).
# No toca el túnel, ni el Dockerfile de app/, ni otros contenedores.
set -euo pipefail
BASE="${BASE:-$HOME/docker/cepremix}"
URL=http://localhost:8000

esperar() {  # la app nueva o anterior responde
  for _ in $(seq 1 60); do curl -fs -m2 -o /dev/null "$URL/health" && return 0; sleep 1; done
  return 1
}

volver() {
  docker image inspect cepremix:anterior >/dev/null
  docker tag cepremix:anterior cepremix:latest
  docker compose up -d --no-build --force-recreate cepremix
  esperar && echo "Versión anterior en marcha."
}

activar_correo() {  # las variables llegan al contenedor sin editar docker-compose.yml
  [[ -f correo.env ]] || return 0
  if [[ ! -f docker-compose.override.yml ]]; then
    printf 'services:\n  cepremix:\n    env_file:\n      - ./correo.env\n' > docker-compose.override.yml
  elif ! grep -q 'correo.env' docker-compose.override.yml; then
    echo "AVISO: añade 'env_file: [./correo.env]' a cepremix en docker-compose.override.yml"
  fi
}

correo() {
  CEPREMIX_ENV_FILE="$BASE/correo.env" python3 repo/scripts/configurar_correo.py
  activar_correo
  docker compose up -d --no-build cepremix
  esperar && estado
}

# Cabecera que pone Cloudflare: así responde lo mismo que a quien entra desde internet
estado() { curl -fs -H 'CF-Connecting-IP: 127.0.0.1' "$URL/api/auth/config" && echo; }

cloudflare() {
  if grep -q '^SMTP_HOST=.' correo.env 2>/dev/null; then
    echo "Ya hay un Gmail configurado en correo.env y tiene prioridad. Borra sus líneas SMTP_* para usar Cloudflare."; exit 1
  fi
  touch correo.env; chmod 600 correo.env
  grep -q '^REGISTER_WITH_ACCESS=' correo.env || echo 'REGISTER_WITH_ACCESS=on' >> correo.env
  activar_correo
  docker compose up -d --no-build cepremix
  esperar && estado
}

actualizar() {
  echo "== 1/5 Código"
  git -C repo pull --ff-only
  # Si este mismo script cambió, seguir con la versión nueva
  if [[ -z "${YA_BAJADO:-}" ]]; then YA_BAJADO=1 exec bash repo/deploy/servidor/actualizar.sh; fi

  echo "== 2/5 Compilar la web"
  docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$BASE/repo/frontend:/web" -w /web node:22-slim \
    sh -c 'npm ci --no-audit --no-fund && npm run build'
  [[ -f repo/frontend/dist/index.html ]]

  echo "== 3/5 Copia de seguridad"
  local copia="respaldos/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$copia"
  docker exec cepremix python -c "import sqlite3; a=sqlite3.connect('/data/cepremix.db'); b=sqlite3.connect('/data/respaldo.tmp'); a.backup(b); b.close()"
  cp data/respaldo.tmp "$copia/cepremix.db"
  cp data/*.json "$copia/"
  cp -r app "$copia/app"
  docker tag "$(docker inspect cepremix --format '{{.Image}}')" cepremix:anterior

  echo "== 4/5 Instalar"
  mkdir -p app/scripts app/frontend
  cp repo/*.py repo/requirements.txt repo/index.html app/
  cp repo/scripts/*.py app/scripts/
  rm -rf app/frontend/dist
  cp -r repo/frontend/dist app/frontend/dist
  activar_correo
  docker compose up -d --build cepremix

  echo "== 5/5 Comprobar"
  if ! esperar; then
    docker compose logs --tail 30 cepremix
    echo "La versión nueva no arranca: vuelvo a la anterior."
    volver
    exit 1
  fi
  estado
  echo "Listo. Copia en $BASE/$copia"
}

# Dentro de una función: bash ya la leyó entera aunque git cambie este archivo
main() {
  cd "$BASE"
  [[ -f docker-compose.yml && -d app && -d repo ]] || { echo "Falta docker-compose.yml, app/ o repo/ en $BASE"; exit 1; }
  case "${1:-actualizar}" in
    actualizar|correo|cloudflare|volver) "${1:-actualizar}" ;;
    *) echo "Uso: actualizar.sh [correo|cloudflare|volver]"; exit 1 ;;
  esac
}
main "$@"; exit
