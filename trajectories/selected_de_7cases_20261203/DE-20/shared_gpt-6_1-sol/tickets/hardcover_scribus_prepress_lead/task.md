# Work Order — Hardcover French-Joint Casewrap (`Scribus 1.5`), Turn-In Bleed & FOGRA39 TAC (`hardcover_scribus_prepress_lead`)

## Objective
Switch **Qt5 Assistant** to filter `FOGRA39_CASEWRAP_2026` and inspect `book_chapter_folios` and `bindery_board_specs` in **DB Browser** (``/srv/desk_vault/upress_production.sqlite``) per ``/workspace/docs/SOP_Casewrap_Scribus.pdf``.

Configure ``/srv/studio_project/hardcover_casewrap.sla`` in **Scribus 1.5.8** (`PAGEWIDTH`, `PAGEHEIGHT`, `15.0 mm` cloth turn-in bleed on all four sides, and all CMYK swatches `<= 290%` TAC), save `.sla` and export ``/srv/studio_project/hardcover_casewrap_press.pdf`, update `[COLOPHON_PREPRESS_BLOCK]` in ``/srv/studio_project/monograph/colophon_registry.tex`` (preserving peer block), commit a Cover finish tier in ``/srv/studio_project/Bindery_PressRun_Cap.xlsx`` (`Ctrl+S`), and write ``/workspace/casewrap_prepress_audit.json`` from ``/workspace/templates/casewrap_prepress_audit.template.json``.
