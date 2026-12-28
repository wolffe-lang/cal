#!/usr/bin/env python3
"""Check that the parser's interactive branch names its documented option."""
from pathlib import Path
import re

source = (Path(__file__).resolve().parents[1] / "args.lu").read_text()
conditions = re.findall(r"(?m)^\s*\}\s*else if ([^\n{]+)\{\n\s*interactive = true\s*$", source)
if len(conditions) != 1 or not re.fullmatch(r'arg == "[^"\n]+"(?: \|\| arg == "[^"\n]+")*\s*', conditions[0]):
    raise SystemExit("FAIL cal-interactive-option: interactive parser branch changed shape")
accepted = set(re.findall(r'arg == "([^"]+)"', conditions[0]))
if "--interactive" not in accepted:
    raise SystemExit("FAIL cal-interactive-option: parser refuses the advertised --interactive spelling")
if not {"-i", "interactive"} <= accepted:
    raise SystemExit("FAIL cal-interactive-option: existing interactive spellings changed")
print("PASS cal-interactive-option -i interactive --interactive")
