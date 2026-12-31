#!/bin/sh
# golden/export.sh: cal export on a copy of the test calendar, in a fresh
# export.tmp. check.sh compares what it prints with golden/export.out. Each
# line of the file ends in CR LF: tr shows each CR as ~. DTSTAMP is when the
# copy was made, so it is counted rather than shown.
export CAL_DIR=export.tmp COLUMNS=80 CAL_WEEK_START=
mkdir export.tmp
cp golden/store/events golden/store/todos export.tmp/
# The test calendar's last line has no newline: give it one before adding.
printf '\n' >> export.tmp/events
printf '%s\n' '2026-11-21 Donaudampfschifffahrtsgesellschaftskapitänsmütze, Größe 58; bitte bis Freitag abholen' >> export.tmp/events
printf '%s\n' '2026-11-22 back up C:\cal\events' >> export.tmp/events
printf '%s\n' '2026-11-23 Herzliche Grüße aus Köln und Düsseldorf: Bärbel, Jürgen, Söhne und Töchter' >> export.tmp/events
./cal export > export.tmp/cal.ics 2> export.tmp/errors; echo "exit $?"
cat export.tmp/errors
echo "--- DTSTAMP lines, each a time in UTC:"
grep -c '^DTSTAMP:[0-9]\{8\}T[0-9]\{6\}Z' export.tmp/cal.ics
echo "--- the file, without them:"
grep -v '^DTSTAMP:' export.tmp/cal.ics | tr '\r' '~'
echo "--- a run of days, and one day:"
./cal export 2026-12-20..2027-01-10 2> /dev/null | grep -v '^DTSTAMP:' | tr '\r' '~'
./cal export 2026-11-15 2> /dev/null | grep '^SUMMARY:' | tr '\r' '~'
echo "--- refusals:"
./cal export 2026-11-31; echo "exit $?"
./cal export 2026-11-14 2026-11-15; echo "exit $?"
./cal export 2030-01-01 2> /dev/null; echo "exit $?"
./cal export 2030-01-01 2>&1 | tail -1
CAL_DIR=export.tmp/none ./cal export; echo "exit $?"
