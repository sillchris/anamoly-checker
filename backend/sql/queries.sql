-- Per-vendor outliers using Tukey's IQR fences (SQL version of rules/outliers.py).
--
-- Matches the Python rule:
--   * vendor names are normalized (lowercased, whitespace collapsed) before grouping
--   * vendors with fewer than 5 transactions are skipped
--   * fences are Q1 - 1.5 * IQR and Q3 + 1.5 * IQR
--
-- Note: PERCENTILE_CONT interpolates like Python's quantiles(method="inclusive"),
-- not Python's default "exclusive" method, so borderline rows can differ.

WITH normalized AS (
    SELECT
        id,
        amount,
        lower(regexp_replace(btrim(vendor), '\s+', ' ', 'g')) AS vendor_key
    FROM transactions
),

quartiles AS (
    SELECT
        vendor_key,
        PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY amount) AS q1,
        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY amount) AS q3
    FROM normalized
    GROUP BY vendor_key
    HAVING COUNT(*) >= 5
),

fences AS (
    SELECT
        vendor_key,
        q1 - 1.5 * (q3 - q1) AS lower_bound,
        q3 + 1.5 * (q3 - q1) AS upper_bound
    FROM quartiles
)

SELECT
    n.id,
    n.vendor_key AS vendor,
    n.amount,
    round(f.lower_bound::numeric, 2) AS lower_bound,
    round(f.upper_bound::numeric, 2) AS upper_bound
FROM normalized AS n
JOIN fences AS f USING (vendor_key)
WHERE n.amount < f.lower_bound
   OR n.amount > f.upper_bound
ORDER BY n.id;