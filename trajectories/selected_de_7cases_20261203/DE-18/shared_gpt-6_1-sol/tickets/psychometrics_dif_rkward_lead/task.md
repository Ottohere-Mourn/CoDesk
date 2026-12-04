# Work Order — Mantel-Haenszel DIF Purification & Chained Linear Equating (`RKWard`) (`psychometrics_dif_rkward_lead`)

## Objective
Switch **Qt5 Assistant** to filter `ETS_MH_DIF_EQUATING_2026` and inspect ``/srv/desk_vault/national_psychometrics.sqlite`` in **DB Browser** to screen rapid-guessing examinees, remove ETS Category-C DIF anchor items, and compute purified Chained Linear Equating of Form B cut-score `26.0` onto the Form A scale per ``/workspace/docs/SOP_DIF_Equating.pdf``.

Update `[SECTION_A_DIF_EQUATING]` in ``/srv/studio_project/psychometrics_joint_master.R`` inside **RKWard** and row `DIF_EQUATING` in ``/srv/studio_project/psychometrics_results.csv`` (preserving peer sections/rows), commit a cap-compliant anchor tier in ``/srv/studio_project/Assessment_Program_Cap.xlsx`` (`Ctrl+S`), and write ``/workspace/dif_equating_audit.json`` from ``/workspace/templates/dif_equating_audit.template.json``.
