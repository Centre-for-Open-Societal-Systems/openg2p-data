#!/bin/bash
# Decide whether this Jenkins build may publish the db-seed image. Calls neither
# aws nor docker; run it before anything that talks to ECR.
#
#   publish_gate.sh        exit 0: publish; exit 1: refused, with the reason
#
# The OAN naming standard (oan-helm docs/release/naming-standard.md, section 6)
# publishes the develop build and releases only: a pull request build or any
# other branch build "is never published". So a build publishes only when it is
#   - a tag build (TAG_NAME set), or
#   - the develop branch (BRANCH_NAME=develop),
# and never when it belongs to a pull request (CHANGE_ID set), whatever its
# branch is called. There is no parameter that overrides this. The Jenkinsfile's
# `when` skips the stages for every other build; this is the second line, for a
# build that reaches them anyway. An unknown build (no Jenkins environment) is
# refused.
#
#   publish_gate.sh main   exit 0 only for the main branch build (not a pull request, not a tag): it publishes no
#                          build of its own, it tags the develop image built from main's code
#                          (scripts/ci/publish_main.sh). Any other build is refused here.
set -u

refuse() { echo "FAIL not publishing: $1" >&2; exit 1; }

if [ "${1:-}" = main ]; then
    if [ -n "${CHANGE_ID:-}" ]; then
        refuse "pull request build (${BRANCH_NAME:-?}, change ${CHANGE_ID}); only the main branch build publishes from main"
    elif [ -n "${TAG_NAME:-}" ]; then
        refuse "tag build ${TAG_NAME}; only the main branch build publishes from main"
    elif [ "${BRANCH_NAME:-}" != main ]; then
        refuse "branch build '${BRANCH_NAME:-unknown}'; only the main branch build publishes from main"
    fi
    echo "ok   main build may publish main's image (tagged from develop's, never built)"
    exit 0
elif [ -n "${1:-}" ]; then
    refuse "unknown mode '$1'"
fi

if [ -n "${CHANGE_ID:-}" ]; then
    refuse "pull request build (${BRANCH_NAME:-?}, change ${CHANGE_ID}); a pull request build is never published"
elif [ -n "${TAG_NAME:-}" ]; then
    echo "ok   tag build ${TAG_NAME} may publish"
elif [ "${BRANCH_NAME:-}" = develop ]; then
    echo "ok   develop build may publish"
else
    refuse "branch build '${BRANCH_NAME:-unknown}'; only develop and tag builds are published"
fi
