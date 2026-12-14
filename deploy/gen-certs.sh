#!/bin/bash
# Generate a self-signed cert for the browser demo (mic needs a secure context).
# Browsers will warn once; click "Advanced -> Proceed" and the mic works.
# Run ON the mini:  bash deploy/gen-certs.sh [LAN_IP]
set -e
cd "$(dirname "$0")/.."
IP="${1:-127.0.0.1}"   # 需要局域网设备访问时传入 mini 的 LAN IP
mkdir -p certs
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
  -keyout certs/key.pem -out certs/cert.pem \
  -subj "/CN=xiaozhi-gateway" \
  -addext "subjectAltName=IP:${IP},IP:127.0.0.1,DNS:localhost"
chmod 600 certs/key.pem
echo "certs ready: certs/cert.pem certs/key.pem (restart gateway to enable HTTPS)"
