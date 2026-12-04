# OC-16 Archive Output Contract

`out/asset_inventory.csv` exact ordered columns: `source_path,source_sha256,archive_path,archived_sha256,retention_class`. `out/archive_audit.json` exact keys: `source_files,manifest_rows,physical_mib,legal_hold_files,unresolved_aliases`. The manifest must enumerate source regular files and resolved aliases; held records remain regular files in both source and archive. `archive_manifest.pdf` is at most three pages.
