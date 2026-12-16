#!/bin/sh
# golden/screen.sh: cal -i in a pseudo-terminal, driven by the pty driver
# named by PTYDRIVE (check.sh skips this when it is not set). Each run must
# end with the terminal as it was: raw mode off, the alternate screen left.
D="python3 -I $PTYDRIVE"
$D ./cal 24 80 'screen:November 2026 | screen:q quits | send:q' -i -d 2026-11-10
$D ./cal 24 80 'screen:November 2026 | send:\x03' -i -d 2026-11-10
CAL_DEBUG=trap EXIT=134 $D ./cal 24 80 'screen:November 2026 | send:!' -i -d 2026-11-10
./cal -i < /dev/null; echo "exit $?"
TERM=dumb EXIT=1 $D ./cal 24 80 'expect:TERM is dumb' -i
