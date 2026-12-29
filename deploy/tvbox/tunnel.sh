#!/data/data/com.termux/files/usr/bin/sh
# Túnel rápido de Cloudflare hacia CEPREMIX (:8081). La URL cambia en cada arranque:
# queda escrita en ~/apps/tunnel-url.txt
LOG=~/apps/logs/tunnel.log
: > $LOG
nohup cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8081 >> $LOG 2>&1 &
echo $! > ~/apps/tunnel.pid
for i in $(seq 1 60); do
  U=$(grep -o "https://[a-z0-9-]*\.trycloudflare\.com" $LOG | head -1)
  [ -n "$U" ] && { echo "$U" > ~/apps/tunnel-url.txt; echo "$U"; exit 0; }
  sleep 1
done
echo "sin URL todavía (ver $LOG)"
