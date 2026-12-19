#!/bin/sh
# Container start: finish the protected ingestion step BEFORE the service accepts requests, then run it.
# The investigation-file key arrives only as a runtime secret from the host (never a build argument, an ENV line or a layer).
# Without it the service still starts, with the investigation file marked unreadable (the public index built into the image).
set -e
cd /srv
# Password sign-in (only when the host supplies both): the signing key and the password-hash store arrive as runtime secrets and are
# written to private files outside the repository, then removed from the environment before the service starts.
if [ -n "${AUTH_SIGNING_KEY_PEM:-}" ] && [ -n "${CREDENTIALS_JSON:-}" ]; then
  umask 077
  mkdir -p /tmp/auth
  printf '%s\n' "$AUTH_SIGNING_KEY_PEM" > /tmp/auth/signing.pem
  printf '%s' "$CREDENTIALS_JSON" > /tmp/auth/users.json
  export AUTH_SIGNING_KEY_FILE=/tmp/auth/signing.pem CREDENTIALS_FILE=/tmp/auth/users.json
  unset AUTH_SIGNING_KEY_PEM CREDENTIALS_JSON
fi
if [ -n "${SIU_PDF_KEY:-}" ]; then
  python -m lanesure.ingest.run --protected || echo "protected ingestion failed: the investigation file stays unreadable" >&2
else
  echo "SIU_PDF_KEY not set: the investigation file stays unreadable" >&2
fi
exec python app/app.py
