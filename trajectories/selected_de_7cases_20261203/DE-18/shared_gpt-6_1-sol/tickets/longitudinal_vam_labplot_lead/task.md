# Work Order — REML Mixed-Effects School VAM (`RKWard`) & Speed-Accuracy Curve (`LabPlot 2`) (`longitudinal_vam_labplot_lead`)

## Objective
Switch **Qt5 Assistant** to filter `IES_REML_VAM_2026`, audit `student_longitudinal_gains` in **DB Browser** (``/srv/desk_vault/national_psychometrics.sqlite``), fit the REML random-intercept school value-added model in **RKWard**, and fit the 3-parameter speed-accuracy asymptote curve on ``/srv/studio_project/speed_accuracy_trials.csv`` in **LabPlot 2** (exporting ``/srv/studio_project/sat_asymptote_plot.png`) per ``/workspace/docs/SOP_REML_VAM.pdf``.

Update `[SECTION_B_REML_VAM]` in ``/srv/studio_project/psychometrics_joint_master.R`` and row `REML_VAM_SAT` in ``/srv/studio_project/psychometrics_results.csv`` (preserving Section A), commit a cap-compliant proctoring tier in ``/srv/studio_project/Assessment_Program_Cap.xlsx`` (`Ctrl+S`), and write ``/workspace/vam_sat_audit.json`` from ``/workspace/templates/vam_sat_audit.template.json``.
