#!/data/data/com.termux/files/usr/bin/sh
# Arranca (o reinicia) las apps del servidor. Lo llama ~/.termux/boot/start-server
PIDF=~/apps/cepremix.pid
cd ~/apps/cepremix || exit 1
if [ -f $PIDF ]; then kill $(cat $PIDF) 2>/dev/null; sleep 2; fi
pkill -f "bin/python main.py" 2>/dev/null; sleep 1
set -a; . ./cepremix.env; set +a
nohup python main.py >> ~/apps/logs/cepremix.log 2>&1 &
echo $! > $PIDF
