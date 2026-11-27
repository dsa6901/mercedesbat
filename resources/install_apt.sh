#!/bin/bash
# Installation des dependances du plugin mercedesbat (environnement Python dedie)
PROGRESS_FILE=/tmp/jeedom/mercedesbat/dependance
[ -n "$1" ] && PROGRESS_FILE=$1
mkdir -p "$(dirname "$PROGRESS_FILE")"
DIR="$(cd "$(dirname "$0")" && pwd)"
echo 0 > "$PROGRESS_FILE"
echo "Installation des paquets systeme"
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip
echo 40 > "$PROGRESS_FILE"
echo "Creation de l'environnement Python"
rm -rf "$DIR/venv"
python3 -m venv "$DIR/venv"
echo 60 > "$PROGRESS_FILE"
"$DIR/venv/bin/pip" install --upgrade pip
"$DIR/venv/bin/pip" install "requests>=2.28" "protobuf>=5.29,<7" "websocket-client>=1.6"
echo 100 > "$PROGRESS_FILE"
echo "Installation terminee"
rm -f "$PROGRESS_FILE"
