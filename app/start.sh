#!/bin/sh
# Container start: finish the protected ingestion step BEFORE the service accepts requests, then run it.
# The investigation-file key arrives only as a runtime secret from the host (never a build argument, an ENV line or a layer).
# Without it the service still starts, with the investigation file marked unreadable (the public index built into the image).
set -e
cd /srv
if [ -n "${SIU_PDF_KEY:-}" ]; then
  python -m lanesure.ingest.run --protected || echo "protected ingestion failed: the investigation file stays unreadable" >&2
else
  echo "SIU_PDF_KEY not set: the investigation file stays unreadable" >&2
fi
exec python app/app.py
