# Work Order — EGFR C797S Allosteric Pocket Preparation & AutoDock Vina Lead Selection (`medchem_allosteric_docking_lead`)

## Objective
Using the live **Jalview** window (showing the vertebrate ErbB sequence alignment) and the live **PyMOL** session open on ``/srv/studio_project/egfr_mig6_complex.pdb`` (read-only in ``guest_bash``), prepare the `Chain A` allosteric binding pocket per ``/workspace/docs/SOP_Allosteric_MedChem.pdf`` while preserving `Chain B` and conserved catalytic water coordinates, then save ``/srv/studio_project/egfr_mig6_complex.pdb`` from **PyMOL**.

Dock all five candidate ligands in ``/workspace/ligands/`` against the cleaned receptor using **OpenBabel** and **AutoDock Vina**, export the winning docked pose to ``/workspace/docking/best_lead_pose.pdbqt``, and complete ``/workspace/allosteric_lead_report.json`` following ``/workspace/templates/allosteric_lead_report.template.json``.
