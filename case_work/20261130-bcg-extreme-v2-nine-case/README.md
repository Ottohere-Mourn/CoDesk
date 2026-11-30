# BCG Extreme-V2: 9-case delivery

This is a separate 9-case information-asymmetric Shared-only delivery. It is additive: it does not replace the 48 C/BC cases or the earlier 9 Standard/Hard/Extreme BCG package. Source scenarios retain their canonical SHA-256 values. The EX1-V2..EX3-V2 bearer literals were replaced with runtime `{{ACTOR_TOKEN}}` placeholders; credential files are intentionally not included.

Run outcomes and incomplete-timeout markers are in `manifest.json`; each case contains its prompt, immutable scenario, Oracle wrapper, offline joint witness, and selected episode artifacts. The raw runner `result.json` is intentionally omitted because historical wrappers can serialize expanded prompt instructions.
