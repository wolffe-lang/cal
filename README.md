# Cal

Cal prints calendars and keeps local events and to-dos. This first release is experimental. It is not a drop-in replacement for another `cal` command.

## Run Cal

Download the GNU/Linux x86-64 or macOS arm64 archive and matching SHA-256 file from the [release page](https://github.com/wolffe-lang/cal/releases). Verify the checksum before extracting into a directory you control. Run `./cal` from the extracted directory, or invoke it by absolute path. Do not replace your system's `cal`.

```sh
./cal --version
./cal -m 11 2026
./cal list 2026-11-09..2026-11-15
./cal add 2026-11-12 14:00-15:30 dentist
./cal todo add 2026-11-15 renew passport
./cal -i
```

Use `--help` for options. `-i` or `--interactive` opens a month view; arrows or `hjkl` move, brackets jump months, braces jump years, `t` returns to today and `q` quits. The screen is for browsing, not editing.

Events and to-dos are stored in `events` and `todos` under `CAL_DIR`, or `$HOME/.cal` if `CAL_DIR` is unset or empty. Back up an existing store before trying the experimental build. There is no network sync or calendar import/export.

## Build and test

Use the pinned Wolf toolchain in `wolf-toolchain.toml`. `tools/fetch-toolchain` stages the compiler and bundled standard library; `tools/build --release` emits `target/release/cal`. The CI check, `python3 -I ci/check.py --host HOST`, builds both tiers and checks command output, store changes, terminal restoration and the native unit suite. Use `x86_64-unknown-linux-gnu` or `aarch64-apple-darwin` for `HOST`.

## Licence

GPL-3.0-or-later with the Wolf Training Data Permission. The exact release tag is the corresponding source for Cal. See the archive’s third-party notices for the linked runtime and standard library.
