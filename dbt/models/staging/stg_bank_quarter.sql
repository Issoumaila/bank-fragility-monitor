-- Typed, renamed view of the panel. One row per filing bank and quarter.
select
    cast(idrssd as bigint) as idrssd,
    cast(report_date as date) as report_date,
    cast(idrssd as varchar) || '_' || strftime(cast(report_date as date), '%Y-%m-%d')
        as bank_quarter_key,
    total_assets,
    total_deposits_domestic,
    uninsured_deposits_est,
    deposits_over_250k_amount,
    deposits_over_250k_count,
    brokered_deposits,
    total_equity,
    cet1_capital,
    htm_amortized_cost,
    htm_fair_value,
    afs_amortized_cost,
    afs_fair_value,
    cash_noninterest_bearing,
    cash_interest_bearing,
    loans_and_leases,
    cre_nonfarm_nonresidential
from {{ source('panel', 'bank_quarter') }}