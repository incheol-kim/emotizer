#!/bin/sh
# Starts the String Emotizer. On the first run uv fetches Python and the packages (pyproject.toml,
# uv.lock); nothing else has to be installed.
#   ./run.sh                      the page in the browser, on the usual port (5858)
#   ./run.sh 5860                 the page on another port
#   ./run.sh piece.mid            the page with that file open (a port may follow: ./run.sh piece.mid 5860)
#   ./run.sh list piece.mid       a command of the program (list, render): whatever is written goes to it
# ./kill.sh ends the servers that are running, whatever their ports.
if ! command -v uv >/dev/null 2>&1; then
  echo "uv was not found. Install it once (https://docs.astral.sh/uv/):"
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "and run this file again."
  exit 1
fi
# With nothing after it the page is started (string-emotizer serve).
if [ $# -eq 0 ]; then set -- serve; fi
exec uv run --project "$(dirname "$0")" string-emotizer "$@"
