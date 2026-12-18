#!/usr/bin/env bash
# Run the pytest suite and the fixture check in containers, one per supported base:
#   ci/run-containers.sh            all of them
#   ci/run-containers.sh debian12   just one
# Needs podman. Dependencies are installed with the network on, into a local image
# (wow-tts-fix-ci:<name>); the tests then run with --network=none and the repository
# mounted read-only, so they can neither download anything nor change the checkout.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)

declare -A IMAGE=(
  [python38]=docker.io/library/python:3.8-slim
  [ubuntu2204]=docker.io/library/ubuntu:22.04
  [debian12]=docker.io/library/debian:12
  [fedora]=registry.fedoraproject.org/fedora:latest
  [tumbleweed]=registry.opensuse.org/opensuse/tumbleweed:latest
  [arch]=docker.io/library/archlinux:latest
)
declare -A SETUP=(
  [python38]="pip install --no-cache-dir --quiet 'pytest<9'"
  [ubuntu2204]="apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-pytest >/dev/null"
  [debian12]="apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-pytest >/dev/null"
  [fedora]="dnf install -y -q python3 python3-pytest >/dev/null"
  [tumbleweed]="zypper --non-interactive --quiet install python3 python3-pytest >/dev/null"
  [arch]="pacman -Sy --noconfirm --needed python python-pytest >/dev/null"
)
ORDER=(python38 ubuntu2204 debian12 fedora tumbleweed arch)

names=("$@")
[[ ${#names[@]} -gt 0 ]] || names=("${ORDER[@]}")

declare -A RESULT
for name in "${names[@]}"; do
  [[ -n ${IMAGE[$name]:-} ]] || { echo "unknown: $name (one of: ${ORDER[*]})" >&2; exit 2; }
  local_image="localhost/wow-tts-fix-ci:$name"
  echo "=== $name (${IMAGE[$name]})"
  if ! podman image exists "$local_image"; then
    cid=$(podman run -d "${IMAGE[$name]}" sh -c "${SETUP[$name]}")
    if [[ $(podman wait "$cid") != 0 ]]; then
      podman logs "$cid" | tail -20; podman rm -f "$cid" >/dev/null
      RESULT[$name]="setup failed"; continue
    fi
    podman commit -q "$cid" "$local_image" >/dev/null
    podman rm -f "$cid" >/dev/null
  fi
  if podman run --rm --network=none -v "$repo:/src:ro,Z" -w /src \
      -e PYTHONDONTWRITEBYTECODE=1 -e LC_ALL=C.UTF-8 "$local_image" \
      sh -c 'python3 --version && python3 -m pytest -q -p no:cacheprovider tests && python3 ci/check_on_fixture.py | tail -1'; then
    RESULT[$name]=passed
  else
    RESULT[$name]=FAILED
  fi
done

echo
echo "=== summary"
status=0
for name in "${names[@]}"; do
  printf '  %-12s %s\n' "$name" "${RESULT[$name]}"
  [[ ${RESULT[$name]} == passed ]] || status=1
done
exit $status
