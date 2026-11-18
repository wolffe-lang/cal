for args in golden/*.args; do
    name=${args%.args}
    env COLUMNS=80 CAL_WEEK_START= $(cat "$name.env" 2>/dev/null) ./cal $(cat "$args") > "$name.out" 2>&1
done