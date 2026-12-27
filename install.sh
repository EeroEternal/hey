#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${HOME}/.local/bin"
TARGET="${TARGET_DIR}/hey"

mkdir -p "${TARGET_DIR}"
chmod +x "${REPO_DIR}/bin/hey"
ln -sf "${REPO_DIR}/bin/hey" "${TARGET}"

echo "Installed: ${TARGET} -> ${REPO_DIR}/bin/hey"

RESOLVED="$(command -v hey || true)"
if [[ -n "${RESOLVED}" && "${RESOLVED}" != "${TARGET}" ]]; then
  echo "WARNING: 'hey' currently resolves to '${RESOLVED}' instead of '${TARGET}'."
  echo "Check your PATH order or remove the conflicting binary/shim."
fi
