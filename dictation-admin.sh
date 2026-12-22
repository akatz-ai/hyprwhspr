#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then
    echo 'Run this script through sudo.' >&2
    exit 1
fi
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
mapfile -t packages < "$script_dir/dictation-packages.txt"
dnf install "${packages[@]}" ydotool
install -d -m 0755 /etc/udev/rules.d
rule=/etc/udev/rules.d/70-hyprwhspr-uinput.rules
expected='KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"'
if [[ -e $rule ]] && [[ $(cat "$rule") != "$expected" ]]; then
    echo "Existing $rule differs; leaving it intact." >&2
    exit 1
fi
printf '%s\n' "$expected" > "$rule"
chmod 0644 "$rule"
modprobe uinput
udevadm control --reload-rules
udevadm trigger --action=add --subsystem-match=misc --sysname-match=uinput
udevadm settle
echo 'Dependencies installed and active-seat uinput access configured.'
