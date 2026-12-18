-- Each bank-quarter under each withdrawal scenario (thousands of USD).
-- Banks without an uninsured deposit figure are excluded: no figure, no stress result.
with banks as (
    select
        bank_quarter_key,
        idrssd,
        report_date,
        total_assets,
        uninsured_deposits,
        -- Floor at 0: a few banks report uninsured above domestic deposits (see tests).
        greatest(total_deposits_domestic - uninsured_deposits, 0) as insured_deposits,
        cash,
        securities_fair_value
    from {{ ref('mart_liquidity') }}
    where uninsured_deposits is not null
),

stressed as (
    select
        b.*,
        s.scenario,
        s.uninsured_runoff * b.uninsured_deposits
            + s.insured_runoff * b.insured_deposits as outflow,
        b.cash + (1 - s.securities_haircut) * b.securities_fair_value as available_liquidity
    from banks as b
    cross join {{ ref('withdrawal_scenarios') }} as s
)

select
    bank_quarter_key || '|' || scenario as stress_key,
    *,
    available_liquidity - outflow as liquidity_surplus,
    available_liquidity >= outflow as survives,
    (available_liquidity - outflow) / nullif(total_assets, 0) as surplus_to_assets
from stressed