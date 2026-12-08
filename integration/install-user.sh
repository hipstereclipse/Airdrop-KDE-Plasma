#!/usr/bin/env bash
set -euo pipefail
source_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
app_dir="$HOME/.local/libexec/airdrop"
data_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}
launcher="$HOME/.local/bin/airdrop-desktop"
stage=${DESTDIR:-}
browse_owly=${1:-"$source_dir/../build/owly/target/release/owly"}
helper_supported() {
  local browse receive
  [[ -x $1 ]] && browse=$("$1" browse --help) && receive=$("$1" receive --help) &&
    [[ $browse == *--json* && $receive == *--json* ]]
}
if helper_supported "$browse_owly"; then
  if ! cmp -s "$browse_owly" "$stage$app_dir/owly"; then
    install -Dm755 "$browse_owly" "$stage$app_dir/owly"
  fi
elif [[ $# -gt 0 ]] || ! helper_supported "$stage$app_dir/owly"; then
  printf '%s\n' "Run ./scripts/build-owly.sh, then rerun this installer." >&2
  exit 1
fi
install -Dm755 "$source_dir/airdrop-desktop.py" "$stage$app_dir/airdrop-desktop.py"
install -Dm644 "$source_dir/airdrop_ui.py" "$stage$app_dir/airdrop_ui.py"
install -Dm644 "$source_dir/assets/signal-buoy.jpg" "$stage$app_dir/assets/signal-buoy.jpg"
install -Dm644 "$source_dir/assets/airdrop-desktop.png" "$stage$app_dir/assets/airdrop-desktop.png"
install -Dm644 "$source_dir/assets/airdrop-desktop.png" "$stage$data_dir/icons/hicolor/128x128/apps/airdrop-desktop.png"
install -Dm644 "$source_dir/../README.md" "$stage$app_dir/README.md"
install -d "$stage$app_dir/docs/screenshots"
install -m644 "$source_dir"/../docs/screenshots/*.jpg "$stage$app_dir/docs/screenshots/"
install -d "$stage$(dirname -- "$launcher")" "$stage$data_dir/applications" "$stage$data_dir/kio/servicemenus"
ln -sfn ../libexec/airdrop/airdrop-desktop.py "$stage$launcher"

# The launcher must also work when ~/.local/bin is absent from Plasma's PATH.
/usr/bin/python3 - "$launcher" "$source_dir" "$stage$data_dir" <<'PY'
from pathlib import Path
import sys

launcher, source, data = sys.argv[1:]
if "=" in launcher:
    raise SystemExit("Desktop Entry executable paths cannot contain an equals sign.")
backslash = chr(92)
escaped = "".join(backslash + char if char in (backslash, '"', "$", chr(96)) else char
                  for char in launcher)
exec_value = escaped.replace(backslash, backslash * 2).replace("%", "%%")
for char, code in ((chr(9), "t"), (chr(10), "n"), (chr(13), "r")):
    exec_value = exec_value.replace(char, backslash + code)
entries = (
    ("airdrop.desktop", "applications", 0o644),
    ("airdrop-send.desktop", "kio/servicemenus", 0o755),
)
for name, directory, mode in entries:
    template = (Path(source) / name).read_text(encoding="utf-8")
    entry = Path(data) / directory / name
    entry.write_text(template.replace("Exec=airdrop-desktop %F", f'Exec="{exec_value}" %F'),
                     encoding="utf-8")
    entry.chmod(mode)
PY

if [[ -z $stage ]] && command -v update-desktop-database >/dev/null; then
  update-desktop-database "$data_dir/applications"
fi
printf '%s\n' 'Installed AirDrop launcher and Dolphin Send with AirDrop action.'
