#!/bin/sh
# Creates .env and a private Postman environment with new random values. Does nothing if .env already exists.
set -e
cd "$(dirname "$0")"
if [ -f .env ]; then echo ".env already exists, so nothing was changed."; exit 0; fi
random() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }
key=$(random 16)
password="Aa1$(random 8)"
umask 077
cat > .env <<EOF
DB_PASSWORD=$(random 16)
JWT_SECRET=$(random 32)
TEST_MODE=true
TEST_KEY=$key
SEED_PASSWORD=$password
EOF
sed -e "s/__TEST_KEY__/$key/" -e "s/__SEED_PASSWORD__/$password/" postman/environment.template.json > postman/local.postman_environment.json
echo "Created .env and postman/local.postman_environment.json. Next: docker compose up --build"
