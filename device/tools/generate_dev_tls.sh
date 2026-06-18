#!/usr/bin/env bash
set -euo pipefail

IP_ADDRESS="${1:-115.190.199.42}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TLS_DIR="${ROOT_DIR}/tls-dev"
CERTS_DIR="${ROOT_DIR}/main/certs"

mkdir -p "${TLS_DIR}" "${CERTS_DIR}"

openssl genrsa -out "${TLS_DIR}/ca.key" 2048
openssl req -x509 -new -nodes -key "${TLS_DIR}/ca.key" -sha256 -days 3650 \
  -out "${TLS_DIR}/ca.crt" -subj "/CN=edge-volly-dev-ca"

openssl genrsa -out "${TLS_DIR}/server.key" 2048
openssl req -new -key "${TLS_DIR}/server.key" -out "${TLS_DIR}/server.csr" \
  -subj "/CN=${IP_ADDRESS}"

cat > "${TLS_DIR}/server.ext" <<EOF
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:${IP_ADDRESS}
EOF

openssl x509 -req -in "${TLS_DIR}/server.csr" \
  -CA "${TLS_DIR}/ca.crt" -CAkey "${TLS_DIR}/ca.key" -CAcreateserial \
  -out "${TLS_DIR}/server.crt" -days 825 -sha256 -extfile "${TLS_DIR}/server.ext"

cp "${TLS_DIR}/ca.crt" "${CERTS_DIR}/ca.crt"

echo "Generated development TLS artifacts for ${IP_ADDRESS}"
echo "CA certificate: ${CERTS_DIR}/ca.crt"
echo "Server certificate: ${TLS_DIR}/server.crt"
echo "Server private key: ${TLS_DIR}/server.key"
