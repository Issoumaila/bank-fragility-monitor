-- Asset and deposit balances cannot be negative.
-- Total equity is not tested: an insolvent bank can report negative equity.
{{ config(severity='warn') }}
select idrssd, report_date
from {{ ref('fact_bank_quarter') }}
where total_assets < 0
   or total_deposits_domestic < 0
   or htm_amortized_cost < 0
   or afs_fair_value < 0
   or loans_and_leases < 0