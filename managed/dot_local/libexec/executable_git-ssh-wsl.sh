#!/bin/sh
# Git supplies its SSH options, then the destination, then the remote command.
# Restrict Windows authentication to the personal GitHub host.
set -eu
windows_ssh=$1
windows_home=$2
github=$3
shift 3

skip=0
for arg in "$@"; do
  if [ "${skip}" = 1 ]; then
    skip=0
    continue
  fi
  case "${arg}" in
    -o | -p) skip=1 ;;
    -*) continue ;;
    "${github}" | "git@${github}")
      exec "${windows_ssh}" -o IdentitiesOnly=yes -i "${windows_home}/.ssh/keys/github-personal.pub" \
        -o "GlobalKnownHostsFile=${windows_home}/.ssh/github_known_hosts" "$@"
      ;;
    *) break ;;
  esac
done
exec ssh "$@"
