#!/bin/bash
# Publish the db-seed image from main: the image develop already built from main's code, tagged, never rebuilt.
#
#   ECR_REGISTRY=<account>.dkr.ecr.<region>.amazonaws.com bash scripts/ci/publish_main.sh
#
# Run by the Jenkinsfile's 'Publish from main' stage (main, not a pull request), with the ECR credentials bound.
#   1. scripts/ci/publish_gate.sh main: only the main branch build (no pull request, no tag) gets past here, before
#      any ECR call.
#   2. scripts/ci/check_promotion.sh main: main's tree is the tree of a staging commit (main changes only by a
#      staging -> main merge commit), so main holds code that was validated on develop and staging.
#   3. scripts/ci/promote_main.py: among the newest <version>-develop.* images, the one whose
#      org.opencontainers.image.revision has main's tree (its packs were proven byte-identical to that code when it
#      was built) gets the tag <version>-main.<build> (scripts/ci/image_names.py) on the same manifest. Same digest;
#      a tag that exists is never moved. The reference, repo:tag@digest, is written to $DIST/image-main.json.
#
# Builds nothing and deploys nothing. Applying the image (pinning it in oan-helm, running a seed) stays a separate,
# approved deployment, as for every image this repository publishes.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${ECR_REGISTRY:?ECR_REGISTRY not set}" "${BUILD_NUMBER:?BUILD_NUMBER not set}" "${DIST:?DIST not set}"
PYTHON=${PYTHON:-python3}
REPOSITORY=$("$PYTHON" scripts/ci/image_names.py repository)

bash scripts/ci/publish_gate.sh main
bash scripts/ci/check_promotion.sh main
mkdir -p "$DIST/reports"
cp reports/release.json "$DIST/reports/release.json"

develop=$("$PYTHON" scripts/ci/image_names.py tag develop 1)
tag=$("$PYTHON" scripts/ci/image_names.py tag main "$BUILD_NUMBER")
ECR_REGISTRY=$ECR_REGISTRY "$PYTHON" scripts/ci/promote_main.py promote --out "$DIST/image-main.json" \
    --tag "$tag" "$REPOSITORY@prefix:${develop%1}"
echo "ok   main publishes $(grep -o '"reference": "[^"]*"' "$DIST/image-main.json" | cut -d'"' -f4)"
