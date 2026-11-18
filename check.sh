#!/bin/sh
# check.sh: build cal, then run every golden case and compare, then run the tests.
# A case is golden/NAME.args (cal's arguments, on one line) beside
# golden/NAME.out (what cal printed when the case was pinned), and maybe
# golden/NAME.env (variables for that case, such as COLUMNS=132).
# Every case runs with COLUMNS=80 and CAL_WEEK_START empty unless its .env
# says otherwise, so the shell it is run from can't change the answer.
# Set WOLF to use a wolf other than the one on path.
"${WOLF:-wolf}" build cal.lu -o cal || exit 2

failed=0

for args in golden/*.args; do
	name=${args%.args}
	vars=$(cat "$name.env" 2>/dev/null)
	want=$(cat "$name.out")
	got=$(env COLUMNS=80 CAL_WEEK_START= $vars ./cal $(cat "$args") 2>&1)

	if [ "$got" = "$want" ]; then
		echo "ok      $name: ${vars:+$vars }cal $(cat "$args")"
	else
		echo "FAILED  $name: ${vars:+$vars }cal $(cat "$args")"
		failed=1
	fi
done

"${WOLF:-wolf}" test . || failed=1

exit $failed
