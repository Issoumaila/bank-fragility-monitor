-- Bank x quarter fact table with the first derived risk metrics.
select
    s.*,
    htm_fair_value - htm_amortized_cost as htm_unrealized_gain,
    afs_fair_value - afs_amortized_cost as afs_unrealized_gain,
    uninsured_deposits_est / nullif(total_deposits_domestic, 0) as uninsured_share,
    total_equity < 0 as is_book_insolvent
from {{ ref('stg_bank_quarter') }} as s
