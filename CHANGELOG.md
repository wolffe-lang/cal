# Changelog

## 0.1.2 — 2026-12-31

An experimental release with one correction: the synopsis of `cal --help` now has a line for `cal -i`. The calendar, the screen and `cal export` are as in 0.1.1.

## 0.1.1 — 2026-12-31

First published release of Cal, a local calendar written in Wolf. It is experimental. Version 0.1.0 was tagged but never published.

- Print month and year calendars with Sunday or Monday as the first weekday.
- List, add and remove events, including simple weekly, monthly and yearly repeats. Keep a separate to-do list with optional due dates.
- Keep the calendar open in a terminal with `cal -i` or `cal --interactive`: month, agenda and to-do panes; dialogs that add, edit and delete events and to-dos; ticking a to-do; and a help box on `?`.
- Write events and to-dos as an iCalendar file with `cal export`, for other calendars to read.
- Install one `cal` executable from a GNU/Linux x86-64 or macOS arm64 archive. It does not replace or install over the system calendar command.

There is no calendar import and no synchronization, and no promise of compatibility with another `cal` implementation.
