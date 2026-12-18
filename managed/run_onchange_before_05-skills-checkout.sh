#!/bin/sh
set -eu

# Match bootstrap.sh on personal machines. Fetch before SSH is set up, push with the personal key.
checkout="${CHEZMOI_DEST_DIR:?}/Code/personal/open-source/skills"
repo=0xA3B/skills
fetch_url="https://github.com/${repo}.git"
push_url="git@github.com:${repo}.git"
if [ ! -e "${checkout}" ] && [ ! -L "${checkout}" ]; then
  git clone --config "remote.origin.pushurl=${push_url}" "${fetch_url}" "${checkout}"
  exit 0
fi

# Never pull a development checkout or repoint a different repository.
if [ ! -e "${checkout}/.git" ]; then
  echo "Expected a ${repo} checkout at ${checkout}" >&2
  exit 1
fi
fetch=$(git -C "${checkout}" config --local --get-all remote.origin.url || true)
push=$(git -C "${checkout}" config --local --get-all remote.origin.pushurl || true)
for url in "${fetch}" "${push:-${fetch}}"; do
  case ${url%.git} in
    "https://github.com/${repo}" | "git@github.com:${repo}" | "ssh://git@github.com/${repo}") ;;
    *)
      echo "Check the origin fetch and push URLs for ${repo} at ${checkout} before retrying." >&2
      exit 1
      ;;
  esac
done
if [ "${push}" != "${push_url}" ]; then
  git -C "${checkout}" remote set-url --push origin "${push_url}"
fi
if [ "${fetch}" != "${fetch_url}" ]; then
  git -C "${checkout}" remote set-url origin "${fetch_url}"
fi
