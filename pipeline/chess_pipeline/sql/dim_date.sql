-- Static calendar, generated once. Keyed on the player's LOCAL date
-- (fact_games.date_key is built from end_time_local), not the UTC date.
SELECT
    CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key,
    CAST(d AS DATE)                        AS full_date,
    year(d)                                AS year,
    quarter(d)                             AS quarter,
    month(d)                               AS month,
    monthname(d)                           AS month_name,
    day(d)                                 AS day,
    isodow(d)                              AS day_of_week,   -- 1 = Monday
    dayname(d)                             AS day_name,
    isodow(d) IN (6, 7)                    AS is_weekend
FROM range(CAST($start_date AS DATE), CAST($end_date AS DATE) + INTERVAL 1 DAY, INTERVAL 1 DAY) AS t(d)
