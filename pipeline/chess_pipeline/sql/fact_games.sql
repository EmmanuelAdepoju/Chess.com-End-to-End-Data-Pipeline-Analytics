-- fact_games: one row per (game_url, username).
-- The same game appears twice if both players are subscribers, once from each side.
--
-- Input:  staged_games  (one neutral row per game, built in Python by stage_games)
-- Params: $username, $tz (IANA timezone, e.g. 'Africa/Lagos'),
--         $archive_year, $archive_month (which Chess.com archive these games came from)
WITH perspective AS (
    SELECT
        *,
        lower(white_username) = lower($username) AS is_white
    FROM staged_games
    WHERE rules = 'chess'  -- drop Chess960 and other variants
      AND lower($username) IN (lower(white_username), lower(black_username))
)
SELECT
    game_url,
    lower($username)                                            AS username,
    game_uuid,

    -- who played whom
    CASE WHEN is_white THEN 'white' ELSE 'black' END            AS color,
    CASE WHEN is_white THEN black_username ELSE white_username END AS opponent_username,
    CASE WHEN is_white THEN white_rating ELSE black_rating END  AS rating,
    CASE WHEN is_white THEN black_rating ELSE white_rating END  AS opponent_rating,

    -- result (FK -> dim_results.result_code)
    CASE WHEN is_white THEN white_result ELSE black_result END  AS result_code,
    CASE WHEN is_white THEN black_result ELSE white_result END  AS opponent_result_code,

    -- time control (folded in from the old dim_time_control)
    time_class,
    time_control,
    CASE
        WHEN time_control LIKE '%/%'   -- daily, e.g. '1/259200' = 3 days per move
            THEN (CAST(split_part(time_control, '/', 2) AS INTEGER) // 86400)::VARCHAR || ' day'
        ELSE
            CASE WHEN CAST(split_part(time_control, '+', 1) AS INTEGER) % 60 = 0
                 THEN (CAST(split_part(time_control, '+', 1) AS INTEGER) // 60)::VARCHAR
                 ELSE round(CAST(split_part(time_control, '+', 1) AS INTEGER) / 60.0, 1)::VARCHAR
            END
            || CASE WHEN time_control LIKE '%+%'
                    THEN '|' || split_part(time_control, '+', 2) ELSE '' END
    END                                                         AS time_control_label,
    rated,

    -- when
    start_time_utc,
    end_time_utc,
    timezone($tz, end_time_utc)                                 AS end_time_local,
    CAST(strftime(timezone($tz, end_time_utc), '%Y%m%d') AS INTEGER) AS date_key,  -- FK -> dim_date
    CASE WHEN start_time_utc IS NOT NULL
         THEN date_diff('second', start_time_utc, end_time_utc) END AS duration_secs,

    -- opening (FK -> dim_openings.opening_id; eco_url kept as a link out to Chess.com)
    opening_id,
    eco,
    eco_url,

    -- the game itself
    full_moves,
    CASE WHEN is_white THEN white_clock_left ELSE black_clock_left END AS clock_left_secs,
    CASE WHEN is_white THEN black_clock_left ELSE white_clock_left END AS opponent_clock_left_secs,
    CASE WHEN is_white THEN white_accuracy ELSE black_accuracy END     AS accuracy,
    CASE WHEN is_white THEN black_accuracy ELSE white_accuracy END     AS opponent_accuracy,
    final_fen,
    moves,

    -- partition keys: the Chess.com archive the games came from. NOT derived from
    -- end_time_utc: archives don't follow UTC month boundaries (the 2024-01 archive
    -- holds games that ended on 1 Feb UTC), and re-fetching a month must overwrite
    -- exactly one partition.
    CAST($archive_year AS INTEGER)                              AS archive_year,
    CAST($archive_month AS INTEGER)                             AS archive_month,
    $tz                                                         AS user_timezone,
    current_timestamp                                           AS ingested_at
FROM perspective
ORDER BY end_time_utc
