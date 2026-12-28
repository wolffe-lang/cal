#!/bin/sh
# Run the checked-in pseudoterminal test with a newly built local cal by default.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 -I "$here/screen.py" "${1:-./cal}"
