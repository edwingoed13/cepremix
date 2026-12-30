#!/usr/bin/env bash
# Publica CEPREMIX en el TV box por ADB (red local).
#   bash deploy/tvbox/deploy.sh            -> front (dist) + backend
#   bash deploy/tvbox/deploy.sh front      -> solo frontend/dist
#   bash deploy/tvbox/deploy.sh back       -> solo backend (.py) y reinicia
# Antes: cd frontend && npm run build
# Variables: BOX (IP del TV box), ADB (ruta a adb.exe)
set -euo pipefail
export MSYS_NO_PATHCONV=1
ROOT="$(cd "$(dirname "$0")/../.." && (pwd -W 2>/dev/null || pwd))"   # ruta Windows (adb.exe no entiende /g/...)
BOX="${BOX:-192.168.100.23}"
ADB="${ADB:-D:/TVBox-Armbian/platform-tools/adb.exe}"
A="$ADB -s $BOX:5555"
T=/data/data/com.termux/files/home
WHAT="${1:-all}"

$ADB connect "$BOX:5555" >/dev/null

# Ejecuta un comando como el usuario de Termux (la build debug permite run-as)
tx() {
  printf '%s\n' "$1" > "$ROOT/deploy/tvbox/.txcmd"
  $A push "$ROOT/deploy/tvbox/.txcmd" /data/local/tmp/txcmd >/dev/null
  rm -f "$ROOT/deploy/tvbox/.txcmd"
  $A shell 'chmod 644 /data/local/tmp/txcmd; run-as com.termux /system/bin/sh -c "export PREFIX=/data/data/com.termux/files/usr HOME=/data/data/com.termux/files/home TMPDIR=/data/data/com.termux/files/usr/tmp LANG=en_US.UTF-8; export PATH=\$PREFIX/bin LD_PRELOAD=\$PREFIX/lib/libtermux-exec-ld-preload.so; cd \$HOME; \$PREFIX/bin/bash /data/local/tmp/txcmd"'
}

if [[ "$WHAT" == all || "$WHAT" == front ]]; then
  [[ -f "$ROOT/frontend/dist/index.html" ]] || { echo "Falta frontend/dist: ejecuta npm run build"; exit 1; }
  echo "== Frontend"
  $A shell rm -rf /data/local/tmp/dist
  $A push "$ROOT/frontend/dist" /data/local/tmp/ | tail -1
  $A shell chmod -R a+rX /data/local/tmp/dist
  tx 'W=~/sites/cepremix; rm -rf $W.new; cp -r /data/local/tmp/dist $W.new && rm -rf $W && mv $W.new $W && echo "front publicado"'
  $A shell rm -rf /data/local/tmp/dist
fi

if [[ "$WHAT" == all || "$WHAT" == back ]]; then
  echo "== Backend"
  for f in main.py music.py accounts.py mailer.py store.py lyrics.py align.py canvas.py turns.py requirements.txt; do
    $A push "$ROOT/$f" "/data/local/tmp/$f" >/dev/null
    $A shell chmod 644 "/data/local/tmp/$f"
  done
  tx 'cd /data/local/tmp && cp main.py music.py accounts.py mailer.py store.py lyrics.py align.py canvas.py turns.py requirements.txt ~/apps/cepremix/ && echo "backend copiado"'
  $A shell 'rm -f /data/local/tmp/main.py /data/local/tmp/music.py /data/local/tmp/accounts.py /data/local/tmp/mailer.py /data/local/tmp/store.py /data/local/tmp/lyrics.py /data/local/tmp/align.py /data/local/tmp/canvas.py /data/local/tmp/turns.py /data/local/tmp/requirements.txt'
  # Desde run-as no siempre se puede matar el proceso viejo: se detiene como root
  $A shell 'for p in $(pgrep -f "bin/python main.py"); do kill $p; done; true' || true
  tx '~/apps/start.sh; for i in $(seq 1 60); do curl -s -m2 -o /dev/null 127.0.0.1:8000/health && { echo "backend arriba"; exit 0; }; sleep 1; done; echo "backend NO responde: revisa ~/apps/logs/cepremix.log"'
fi

echo "== Comprobación"
# Sin -o /dev/null: con MSYS_NO_PATHCONV el curl de Windows no conoce /dev/null
code() { curl -s -m15 -w '\n%{http_code}' "$1" 2>/dev/null | tail -n1 || true; }
echo "web  http://$BOX:8081/  -> $(code "http://$BOX:8081/")"
echo "api  /health            -> $(code "http://$BOX:8081/health")"
tx 'cat ~/apps/tunnel-url.txt 2>/dev/null | sed "s/^/internet: /"' || true
