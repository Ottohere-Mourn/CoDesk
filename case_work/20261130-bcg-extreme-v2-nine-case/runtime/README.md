# Host-private runtime token injection

Source prompts carry only `{{ACTOR_TOKEN}}`. `run_bcg_episode.py` creates independent per-episode tokens under a mode-0600 host-private credentials file, injects them into the staged Actor prompt only for the Episode, redacts exact values from archived text before the sensitive scan, restores source templates, and deletes the credentials file. The authority server never mounts this directory into the Guest. `test_runtime_tokens.py` is an offline test of generation, injection, redaction and restoration. No live token values are distributed.
