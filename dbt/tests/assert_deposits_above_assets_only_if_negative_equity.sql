-- Deposits above total assets is only possible when equity is negative (book insolvency,
-- e.g. 2009-2011 credit losses or 2022 unrealized AFS losses). Any other case is a data error.
select idrssd, report_date, total_assets, total_deposits_domestic, total_equity
from {{ ref('fact_bank_quarter') }}
where total_deposits_domestic > total_assets
  and total_equity >= 0