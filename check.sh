#!/bin/sh
# check.sh: build cal, then run every golden case and compare, then run the tests.
# A case is golden/NAME.args (cal's arguments, on one line) beside
# golden/NAME.out (what cal printed when the case was pinned), and maybe
# golden/NAME.env (variables for that case, such as COLUMNS=132).
# Every case runs with COLUMNS=80, CAL_WEEK_START empty, and CAL_DIR naming a
# directory that doesn't exist (an empty calendar) unless its .env says
# otherwise, so the shell it is run from, and your own calendar, can't change
# the answer.

# Set WOLF to use a wolf other than the one on path.
"${WOLF:-wolf}" build cal.lu -o cal || exit 2

failed=0

for args in golden/*.args; do
	name=${args%.args}
	vars=$(cat "$name.env" 2>/dev/null)
	want=$(cat "$name.out")
	got=$(env COLUMNS=80 CAL_WEEK_START= CAL_DIR=golden/no-store $vars ./cal $(cat "$args") 2>&1)

	if [ "$got" = "$want" ]; then
		echo "ok      $name: ${vars:+$vars }cal $(cat "$args")"
	else
		echo "FAILED  $name: ${vars:+$vars }cal $(cat "$args")"
		failed=1
	fi
done

# golden/writes.sh changes a store made for it, writes.tmp, and
# golden/writes.out is what it printed when it was pinned.
rm -rf writes.tmp
got=$(sh golden/writes.sh 2>&1)
rm -rf writes.tmp

if [ "$got" = "$(cat golden/writes.out)" ]; then
    echo "ok      golden/writes.sh"
else
    echo "FAILED  golden/writes.sh"
    failed=1
fi

# golden/export.sh exports a copy of the test calendar, in export.tmp,
# and golden/export.out is what it printed.
rm -rf export.tmp
got=$(sh golden/export.sh 2>&1)
rm -rf export.tmp
if [ "$got" = "$(cat golden/export.out)" ]; then
    echo "ok      golden/export.sh"
else
    echo "FAILED  golden/export.sh"
    failed=1
fi

# The checked-in driver owns its terminal and verifies that cal gives it back.
if got=$(sh golden/screen.sh 2>&1) && [ "$got" = "$(cat golden/screen.out)" ]; then
    echo "ok      golden/screen.sh"
else
    printf '%s\n' "$got"
    echo "FAILED  golden/screen.sh"
    failed=1
fi

"${WOLF:-wolf}" test . || failed=1

exit $failed
