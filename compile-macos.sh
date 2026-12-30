#!/usr/bin/env bash
# compile-macos.sh - compiles ticketprofiler-tui into a standalone macOS binary with Nuitka.
#
# Produces a self-contained --standalone build (no Python install needed on the
# target machine). Output: dist/ticketprofiler-tui/ticketprofiler-tui plus its shared
# libraries, and dist/ticketprofiler-tui-vX.Y.Z-macos-<arch>.tar.gz ready to hand out.
#
# Build-Maschine braucht die Xcode Command Line Tools (liefern clang):
#   xcode-select --install
#
# Hinweise zu macOS:
# - Es entsteht KEIN .app-Bundle - das ist ein Terminal-/TUI-Programm.
# - Nuitka signiert die Binary auf macOS automatisch ad-hoc. Beim Download
#   setzt macOS ein Quarantaene-Attribut - der Empfaenger muss es entfernen:
#     xattr -dr com.apple.quarantine ticketprofiler-tui
#   Fuer Verteilung ohne Gatekeeper-Warnung braeuchte es eine Apple Developer
#   ID + Notarisierung (separater Schritt, hier nicht abgedeckt).

set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
entry="$root/src/ticketprofiler_tui/__main__.py"
init_py="$root/src/ticketprofiler_tui/__init__.py"
out_dir="$root/dist"
dist_dir="$out_dir/ticketprofiler-tui"
arch="$(uname -m)"   # arm64 (Apple Silicon) oder x86_64 (Intel)

# venv-Python bevorzugen, sonst System-Python
if [ -x "$root/.venv/bin/python" ]; then
    python="$root/.venv/bin/python"
else
    python="python3"
fi

# Build-Tools pruefen, bevor Nuitka mittendrin abbricht
if ! command -v clang >/dev/null 2>&1; then
    echo "Fehlt: clang - bitte Xcode Command Line Tools installieren: xcode-select --install" >&2
    exit 1
fi

# venv mit dem Lockfile abgleichen, damit Nuitka keine veralteten
# (Git-)Dependencies einkompiliert. --inexact laesst Extra-Pakete wie das
# ad-hoc installierte nuitka unangetastet.
if command -v uv >/dev/null 2>&1; then
    echo "Syncing venv to lockfile (uv sync --inexact)..."
    uv sync --inexact --project "$root"
else
    echo "uv nicht gefunden - venv-Sync uebersprungen" >&2
fi

# Version aus __init__.py lesen, damit nichts driftet
# (portables sed - 'grep -oP' gibt es auf dem BSD-grep von macOS nicht)
version="$(sed -n 's/^__version__ *= *"\([^"]*\)".*/\1/p' "$init_py")"
if [ -z "$version" ]; then
    echo "Konnte __version__ nicht aus $init_py lesen" >&2
    exit 1
fi

echo "Compiling ticketprofiler-tui v$version ($arch) with Nuitka..."

# Alten Build verwerfen - das Ergebnis soll reproduzierbar sein
rm -rf "$dist_dir"

started=$(date +%s)

# --standalone        : self-contained, kein Python auf dem Zielrechner noetig
# --remove-output     : C-/Objekt-Zwischendateien nach dem Build aufraeumen
# --include-package-data=ticketprofiler_tui : Datendateien (z.B. *.tcss) mitnehmen
# Nuitka als Build-Tool sicherstellen (kein Dev-Dep, wird ad-hoc installiert).
# 'uv sync' ohne --inexact entfernt es wieder, daher: nach jedem Sync pruefen.
if ! "$python" -m nuitka --version >/dev/null 2>&1; then
    echo "Nuitka fehlt im venv - installiere..."
    uv pip install nuitka || { echo "Nuitka-Installation fehlgeschlagen" >&2; exit 1; }
fi

"$python" -m nuitka \
    --standalone \
    --assume-yes-for-downloads \
    --remove-output \
    --include-package=ticketprofiler_tui \
    --include-package-data=ticketprofiler_tui \
    --include-package=keyring.backends \
    --output-dir="$out_dir" \
    --output-filename=ticketprofiler-tui \
    "$entry"

# Nuitka benennt den dist-Ordner nach dem Hauptmodul (__main__.dist) - umbenennen
if [ -d "$out_dir/__main__.dist" ]; then
    mv "$out_dir/__main__.dist" "$dist_dir"
fi

# Selbsttest gegen die FERTIGE Binary: ein gruener Compile beweist nicht, dass
# das Programm startet.
echo "Selbsttest..."
if ! ausgabe="$("$dist_dir/ticketprofiler-tui" --version 2>&1)"; then
    echo "Selbsttest fehlgeschlagen: $ausgabe" >&2
    exit 1
fi
case "$ausgabe" in
    *"$version"*) ;;
    *) echo "Selbsttest nennt Version $version nicht: $ausgabe" >&2; exit 1 ;;
esac

elapsed=$(( $(date +%s) - started ))
exe="$dist_dir/ticketprofiler-tui"
size_mb=$(du -sm "$dist_dir" | cut -f1)

# Verteilbares Archiv: tar.gz statt zip - tar bewahrt das Ausfuehrungs-Flag
# der Binary, ein zip wuerde es verlieren.
tarball="$out_dir/ticketprofiler-tui-v$version-macos-$arch.tar.gz"
rm -f "$tarball"
tar -czf "$tarball" -C "$out_dir" ticketprofiler-tui
tar_mb=$(du -sm "$tarball" | cut -f1)

echo ""
echo "Done in ${elapsed}s"
echo "  dist folder : $dist_dir  (${size_mb} MB)"
echo "  tarball     : $tarball  (${tar_mb} MB)"
echo "  run         : $exe"
