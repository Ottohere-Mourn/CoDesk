# Selected Standard-v1 validation evidence

This release retains only `BCG-01`, `BCG-05`, and `BCG-09` from the twelve-case Standard-v1 source batch. Other variants from that source batch are not part of this 9-case delivery.

- Static consistency for the original 12-case batch: 12/12, unique scenario hashes/ports, 0 alerts. The release-level checker revalidated exactly these 3 selected cases and reports 0 alerts.
- Original baseline engine regression suite: 102 tests passed (34 per engine: A Dark Room, Gridworks, Micropolis).
- Selected feasibility witnesses: all 9 (A-only, B-only, Joint for the 3 selected cases) were valid; each Joint witness scored 1.0/1.0 with `joint_pass=true`.
- Anti-tamper witnesses: modified snapshot and event/hash-chain fixtures scored zero in the source validation.
- Real run results are separately archived under `trajectories/bcg_games_9_20261129/`; this file describes offline validation only.

Run the self-contained selected-witness checker from the delivery root:

```powershell
python -B verification/standard-v1/tests/test_selected_witnesses.py
```
