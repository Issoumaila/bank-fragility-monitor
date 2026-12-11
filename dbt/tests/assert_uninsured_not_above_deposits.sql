-- Uninsured deposits are a part of deposits. A 5% tolerance absorbs small definition gaps
-- between RC-O and RC. Known exceptions (2002-2019): a few institutions with almost no
-- domestic deposits (e.g. Banco Popular N.A., Wells Fargo Bank Ltd.), amounts below USD 1bn.
{{ config(severity='warn') }}
select idrssd, report_date, uninsured_deposits_est, total_deposits_domestic
from {{ ref('fact_bank_quarter') }}
where uninsured_deposits_est > 1.05 * total_deposits_domestic
