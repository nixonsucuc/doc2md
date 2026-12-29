#!/bin/bash
set -uo pipefail

if [ -f "$HOME/.config/doc2md/env" ]; then
  set -a
  . "$HOME/.config/doc2md/env"
  set +a
fi

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
exec "__DOC2MD__" --json "$@"
