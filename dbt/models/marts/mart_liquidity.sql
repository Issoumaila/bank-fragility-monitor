-- Liquidity indicators per bank and quarter (thousands of USD).
-- Uninsured deposits: reported estimate (RCON5597, banks >= USD 1bn) when available,
-- otherwise the proxy F051 - threshold x F052, with the threshold in force that quarter.
with uninsured as (
    select
        *,
        case when report_date <= date '2009-06-30' then 100 else 250 end
            as insurance_threshold_kusd,
        -- NULL when F051 or F052 is missing: GREATEST ignores NULLs in DuckDB, so test first.
        case
            when deposits_over_250k_amount is null or deposits_over_250k_count is null then null
            else greatest(
                deposits_over_250k_amount
                - (case when report_date <= date '2009-06-30' then 100 else 250 end)
                * deposits_over_250k_count,
                0
            )
        end as uninsured_deposits_proxy
    from {{ ref('fact_bank_quarter') }}
),

liquidity as (
    select
        idrssd,
        report_date,
        bank_quarter_key,
        total_assets,
        total_deposits_domestic,
        brokered_deposits,
        insurance_threshold_kusd,
        coalesce(uninsured_deposits_est, uninsured_deposits_proxy) as uninsured_deposits,
        case
            when uninsured_deposits_est is not null then 'reported'
            when uninsured_deposits_proxy is not null then 'proxy'
        end as uninsured_source,
        coalesce(cash_noninterest_bearing, 0) + coalesce(cash_interest_bearing, 0) as cash,
        coalesce(afs_fair_value, 0) + coalesce(htm_fair_value, 0) as securities_fair_value
    from uninsured
)

select
    *,
    cash + securities_fair_value as hqla_proxy,
    uninsured_deposits / nullif(total_deposits_domestic, 0) as uninsured_share,
    brokered_deposits / nullif(total_deposits_domestic, 0) as brokered_share,
    (cash + securities_fair_value) / nullif(uninsured_deposits, 0) as liquidity_coverage_proxy
from liquidity