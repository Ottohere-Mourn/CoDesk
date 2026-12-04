# OC-15 Release Output Contract

`out/release_audit.json` exact keys: `example_run_exit`, `example_rows`, `tag`, `tag_sha`, `pytest_exit`. Tag `v3.0.0` must point to the tested `HEAD`; the migration example is run from the final worktree against the actual generated `fixtures/events.csv`. The public package version and callable API must be present in the final tagged tree. Create `out/datatoolkit.bundle` using `git bundle create out/datatoolkit.bundle --all` and verify it with `git bundle verify`; the Host Oracle clones this captured bundle to inspect the tagged source tree.
