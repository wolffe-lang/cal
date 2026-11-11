#!/bin/sh
# check.sh: build cal, then run every golden case and compare, then run the tests.
# A case is golden/NAME.args (cal's arguments, on one line) beside
# golden/NAME.out (what cal printed when the case was pinned).
# Set WOLF to use a wolf other than the one on path.
"${WOLF:-wolf}" build cal.lu -o cal || exit 2

failed=0

for args in golden/*.args; do
	name=${args%.args}
	want=$(cat "$name.out")
	got=$(./cal $(cat "$args") 2>&1)

	if [ "$got" = "$want" ]; then
		echo "ok      $name: cal $(cat "$args")"
	else
		echo "FAILED  $name: cal $(cat "$args")"
		failed=1
	fi
done

"${WOLF:-wolf}" test . || failed=1

exit $failed
