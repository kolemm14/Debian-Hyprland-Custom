#!/usr/bin/env bash
# Fil3s as the "Open" and "Save" dialog of other programs (Firefox downloads, Geany, Kate, GIMP, anything GTK or Qt).
#
#   fil3s-chooser.sh on       use Fil3s for those dialogs
#   fil3s-chooser.sh off      go back to the dialogs the system had
#   fil3s-chooser.sh status   say which one is active
#
# How it works: programs do not draw their own file dialogs, they ask xdg-desktop-portal. `on` installs a small service
# (build/end4pC-portal-filechooser) and tells the portal to ask it first; it opens Fil3s in --pick mode and returns what you chose.
# What the portal used before stays as the second choice in ~/.config/xdg-desktop-portal/<desktop>-portals.conf (or portals.conf),
# and `off` leaves that file as it was. Nothing outside your home folder is touched, and no root is needed.
#
# Settings > System > Default Apps > File manager does the same by itself: choosing Fil3s there turns this on, choosing another one turns it off.
# While Fil3s is the default file manager, that page turns it on again when it is opened: to keep it off, choose another file manager.
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

case "${1:-status}" in
  on)
    # The programs find a folder dialog by the default file manager too, so it is set to Fil3s (the same as the setting does).
    python3 "$dir/scripts/system_session.py" --apps-set files end4pC-fil3s.desktop
    python3 "$dir/scripts/system_session.py" --chooser on
    echo "Fil3s is now the file dialog of your programs. Open any program and press Ctrl+O to try it."
    ;;
  off)
    python3 "$dir/scripts/system_session.py" --chooser off
    echo "The file dialogs are the system's again."
    ;;
  status)
    python3 "$dir/scripts/system_session.py" --chooser status
    ;;
  *)
    echo "usage: ${0##*/} on|off|status" >&2
    exit 2
    ;;
esac
