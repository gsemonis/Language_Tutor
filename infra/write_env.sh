#!/usr/bin/env bash
# Write the Speech key and region from Terraform outputs into ../.env.
# Keeps any other lines already in .env. The key is never printed.
set -euo pipefail
cd "$(dirname "$0")"

key=$(terraform output -raw speech_key)
region=$(terraform output -raw speech_region)
env_file=../.env

touch "$env_file"
chmod 600 "$env_file"
tmp=$(mktemp)
grep -v -E '^(AZURE_SPEECH_KEY|AZURE_SPEECH_REGION)=' "$env_file" > "$tmp" || true
printf 'AZURE_SPEECH_KEY=%s\nAZURE_SPEECH_REGION=%s\n' "$key" "$region" >> "$tmp"
mv "$tmp" "$env_file"
chmod 600 "$env_file"
echo "Wrote AZURE_SPEECH_KEY and AZURE_SPEECH_REGION ($region) to .env"
