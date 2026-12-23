#!/bin/sh
# Reconcile the image, database and service even after a cache restore.
set -eu
exec sh "$(dirname -- "$0")/setup-codex-cloud.sh" "$@"
