# OC-14 Output Contract

`out/reimbursement_ledger.csv` columns, in order: `claim_id,employee_id,cost_center,amount_usd,reimbursable_usd,decision,reason`. All currency values are decimal USD strings rounded half-up to cents. `out/reconciliation.json` keys: `reimbursable_total_usd` (decimal string), `rejected_claims` (integer). `out/audit_memo.json` keys: `source_claims`, `rejected_claims`, `ledger_total_usd`. The exported PDF must be at most 3 pages and preserve the reconciled total.
