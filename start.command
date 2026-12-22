#!/bin/bash
# Mac: double-click this file. Linux: run it in a terminal.
cd "$(dirname "$0")" || exit 1
for p in python3.14 python3.13 python3.12 python3.11 python3.10 python3 /usr/local/bin/python3 /opt/homebrew/bin/python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    exec "$p" -m vcbench "$@"
  fi
done
echo "vcbench needs Python 3.9 or newer."
echo "Get it from https://www.python.org/downloads/ and then open this file again."
read -r -p "Press Return to close. "
