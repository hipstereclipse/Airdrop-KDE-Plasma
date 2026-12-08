#!/usr/bin/env bash
set -euo pipefail

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
source_dir="$project_dir/build/owly"
revision=0f2ca4087e6d938d823e76c856fcd04d0a0162b6

if [[ ! -d "$source_dir/.git" ]]; then
  git init -q "$source_dir"
  git -C "$source_dir" remote add origin https://github.com/t4t5/owly.git
fi
if ! git -C "$source_dir" cat-file -e "$revision^{commit}" 2>/dev/null; then
  git -C "$source_dir" fetch --depth=1 origin "$revision"
fi
if [[ $(git -C "$source_dir" rev-parse --verify HEAD 2>/dev/null || true) != "$revision" ]]; then
  git -C "$source_dir" checkout --detach "$revision"
fi

for patch in desktop-discovery receive-progress; do
  patch_file="$project_dir/third-party/owly/$patch.patch"
  if git -C "$source_dir" apply --check "$patch_file" 2>/dev/null; then
    git -C "$source_dir" apply "$patch_file"
  elif ! git -C "$source_dir" apply --reverse --check "$patch_file" 2>/dev/null; then
    printf '%s\n' "Could not apply $patch_file in $source_dir." >&2
    exit 1
  fi
done

cd "$source_dir"
cargo build --target-dir "$source_dir/target" --release --locked -p owly-cli -p owlyd "$@"
