#!/bin/sh
# golden/writes.sh: cal's writes, in a store made for them. check.sh runs it
# from the package directory, in a fresh writes.tmp, and compares what it
# prints with golden/writes.out.
export CAL_DIR=writes.tmp COLUMNS=80 CAL_WEEK_START=

./cal add 2026-11-12 14:00-15:30 dentist
./cal add 2026-11-13   buy   stamps
./cal add 2026-11-31 nothing; echo "exit $?"
./cal add 2026-11-14; echo "exit $?"
./cal add; echo "exit $?"

printf '2026-13-01 kept as it is\n' >> writes.tmp/events

./cal add 2026-11-14 Ada\'s party
./cal list 2026-11-12..2026-11-14
./cal list 2026-11-12 2026-11-14; echo "exit $?"
./cal rm 2
./cal rm 9; echo "exit $?"
./cal rm x; echo "exit $?"

echo "--- writes.tmp/events:"
cat writes.tmp/events

./cal todo add buy stamps
./cal todo add 2026-11-15 renew passport
./cal todo add 2026-11-20 call the bank
./cal todo add; echo "exit $?"
./cal todo done 3
./cal todo done 3; echo "exit $?"
./cal todo undo 3
./cal todo rm 1
./cal todo done 7; echo "exit $?"
./cal todo frob; echo "exit $?"
./cal todo
echo "--- writes.tmp/todos:"
cat writes.tmp/todos
