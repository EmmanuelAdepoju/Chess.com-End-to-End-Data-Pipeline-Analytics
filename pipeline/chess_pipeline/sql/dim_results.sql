-- Static seed. One row per Chess.com result code, from the point of view of the
-- player the code belongs to.
--
-- Fixed vs the Airflow version: `timeout` and `abandoned` are given to the player
-- who LOST, so they're losses (they were mapped to Win and Draw before, which
-- inflated win rates). Variant codes are losses for the same reason.
SELECT * FROM (VALUES
    ('win',                 'win',  'Won'),
    ('checkmated',          'loss', 'Checkmated'),
    ('resigned',            'loss', 'Resigned'),
    ('timeout',             'loss', 'Lost on time'),
    ('abandoned',           'loss', 'Abandoned'),
    ('lose',                'loss', 'Lost'),
    ('kingofthehill',       'loss', 'Opponent king reached the hill'),
    ('threecheck',          'loss', 'Checked for the 3rd time'),
    ('bughousepartnerlose', 'loss', 'Bughouse partner lost'),
    ('agreed',              'draw', 'Draw agreed'),
    ('repetition',          'draw', 'Draw by repetition'),
    ('stalemate',           'draw', 'Stalemate'),
    ('insufficient',        'draw', 'Insufficient material'),
    ('50move',              'draw', 'Draw by 50-move rule'),
    ('timevsinsufficient',  'draw', 'Timeout vs insufficient material')
) AS t(result_code, outcome, description)
