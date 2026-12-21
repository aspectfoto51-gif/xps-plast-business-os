#!/usr/bin/env bash
# Выкладка без Docker на своём компьютере: образы собираются прямо на VM из архива исходников.
#   На компьютере:  tar -czf xps-src.tgz backend frontend infra/backup  → scp в /opt/xps вместе с deploy.sh
#   На VM:          /opt/xps/build-on-server.sh <tag>
set -euo pipefail
cd "$(dirname "$0")"
TAG="${1:?укажите тег (git rev-parse --short HEAD)}"
. ./config.env  # REGISTRY
rm -rf build && mkdir build
tar -xzf xps-src.tgz -C build
docker build -t "${REGISTRY}/xps-backend:${TAG}" build/backend
docker build -t "${REGISTRY}/xps-frontend:${TAG}" build/frontend
docker build -t "${REGISTRY}/xps-backup:${TAG}" build/infra/backup
rm -rf build xps-src.tgz
SKIP_PULL=1 bash ./deploy.sh "$TAG"
