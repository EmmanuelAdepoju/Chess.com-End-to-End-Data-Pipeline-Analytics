// TypeScript mirror of wrapped_stats.schema.json, for the web slides and the
// Remotion video. The JSON Schema is the source of truth; keep this in sync.
// Contract version 1.1.0

export type TimeClass = "bullet" | "blitz" | "rapid" | "daily";
export type Color = "white" | "black";
export type ISODate = string; // "2024-01-22"

export interface WrappedStats {
  contract_version: string;
  generated_at: string; // ISO datetime, UTC
  player: {
    username: string; // lowercase
    timezone: string; // IANA; every local time in the payload uses it
    year: number;
    first_game_date: ISODate | null;
    last_game_date: ISODate | null;
  };
  thresholds: Record<string, number>;
  /** null = no games this year: show the empty-state screen. */
  slides: Slides | null;
}

/** Every slide except intro/formats/record can be null = skip it. */
export interface Slides {
  intro: Intro;
  formats: Formats;
  record: RecordSlide;
  rating_journey: RatingJourney | null;
  progress: Progress | null; // since 1.1.0
  signature_openings: SignatureOpenings | null;
  best_and_worst_openings: BestAndWorstOpenings | null;
  openings_by_color: OpeningsByColor | null; // since 1.1.0
  when_you_play: WhenYouPlay | null;
  streaks: Streaks | null;
  opponents: Opponents | null; // since 1.1.0
  giant_slayer: (GameRef & { rating_gap: number }) | null;
  rival: (Rate & { opponent: string }) | null;
  how_games_end: HowGamesEnd | null;
  checkmate_signature: CheckmateSignature | null; // since 1.1.0
  clutch: Clutch | null;
  accuracy: Accuracy | null;
  persona: Persona | null;
}

export interface Rate {
  games: number;
  wins: number;
  losses: number;
  draws: number;
  win_rate: number | null; // 0..1
}

export interface Opening extends Rate {
  family: string; // "French Defense"
  top_line: string; // "French Defense: Knight Variation"
}

export interface GameRef {
  game_url: string;
  date: ISODate;
  time_class: TimeClass;
  color: Color;
  opponent: string;
  rating: number;
  opponent_rating: number;
  final_fen: string; // draw the board from this
}

export interface Intro {
  games_played: number;
  hours_played: number; // live games only
  days_played: number;
  busiest_day: { date: ISODate; games: number };
}

export interface Formats {
  by_time_class: { time_class: TimeClass; games: number; share: number }[]; // most first
  favourite_time_class: TimeClass;
  favourite_time_control: { label: string; time_class: TimeClass; games: number }; // label "2|1", "10", "3 day"
}

export interface RecordSlide {
  overall: Rate;
  as_white: Rate;
  as_black: Rate;
}

export interface RatingJourney {
  main_time_class: TimeClass;
  by_time_class: {
    time_class: TimeClass;
    games: number;
    start_rating: number;
    end_rating: number;
    change: number;
    peak: { rating: number; date: ISODate };
    low: number;
    series: { date: ISODate; rating: number }[]; // end-of-day, <= 60 points
  }[];
}

export interface BestMonthEntry {
  month: string; // "2024-03", local calendar month
  rating_gain: number; // last rating of the month - last rating before it
  win_rate: number; // 0..1
  games: number; // rated games in the hero time class
}

export interface Progress {
  /** null if fewer than 2 months have >= 10 rated games in the hero time class */
  best_month: {
    time_class: TimeClass; // the rating slide's hero (biggest absolute change)
    by_rating: BestMonthEntry;
    by_win_rate: BestMonthEntry | null; // null if no month has >= 20 games
  } | null;
  /** null if no family has >= 8 games in each half and a gain >= 0.05 */
  most_improved_opening: {
    family: string;
    top_line: string;
    gain: number; // second_half.win_rate - first_half.win_rate
    split_date: ISODate; // midpoint between the first and last game
    first_half: { games: number; win_rate: number };
    second_half: { games: number; win_rate: number };
  } | null;
}

export interface SignatureOpenings {
  as_white: Opening | null;
  as_black: Opening | null;
}

export interface BestAndWorstOpenings {
  min_games: number;
  best: Opening;
  worst: Opening;
}

/** Up to 3 each, never overlapping; null under 2 qualifying families. */
export interface ColorOpenings {
  best: Opening[]; // highest win rate first
  worst: Opening[]; // lowest win rate first
}

export interface OpeningsByColor {
  min_games: number; // per family and colour
  white: ColorOpenings | null;
  black: ColorOpenings | null;
}

export interface WhenYouPlay {
  games_by_hour: number[]; // 24 items, index 0 = midnight
  games_by_weekday: number[]; // 7 items, index 0 = Monday
  favourite_hour: number; // 0..23
  favourite_weekday: number; // ISO 1 = Monday .. 7 = Sunday
  night_owl_share: number; // games ending 22:00-03:59
  best_hour: { hour: number; games: number; win_rate: number } | null;
}

export interface Streak {
  length: number;
  start_date: ISODate;
  end_date: ISODate;
}

export interface Streaks {
  longest_win_streak: Streak | null;
  longest_loss_streak: Streak | null;
  tilt: {
    win_rate_after_win: number;
    win_rate_after_loss: number;
    games_after_win: number;
    games_after_loss: number;
    tilt_gap: number; // > 0 tilts after a loss, < 0 bounces back
  } | null;
}

export interface Opponents {
  distinct_opponents: number; // usernames compared in lowercase
  repeat_opponents: number; // faced 2+ times
  one_off_share: number; // 0..1, games against someone faced once
}

export type Piece = "king" | "queen" | "rook" | "bishop" | "knight" | "pawn";

export interface CheckmateSignature {
  total: number;
  top_piece: Piece; // ties: queen, rook, bishop, knight, pawn, king
  by_piece: Record<Piece, number>; // promotions count as pawn, castling as rook
}

export interface Endings {
  checkmate: number;
  resignation: number;
  timeout: number;
  abandonment: number;
  other: number;
}

export interface HowGamesEnd {
  wins_by: Endings; // wins_by.timeout = opponents you flagged
  losses_by: Endings;
  draws_by: Record<string, number>; // raw codes: repetition, stalemate, agreed...
}

export interface Clutch {
  clutch_seconds: number;
  clutch_wins: number;
  closest_call: (GameRef & { clock_left_secs: number }) | null;
  fastest_checkmate: (GameRef & { moves: number }) | null;
  longest_game: (GameRef & { moves: number }) | null;
}

export interface Accuracy {
  reviewed_games: number;
  average: number; // 0..100
  best: GameRef & { accuracy: number };
}

export type PersonaKey =
  | "speed_demon"
  | "night_owl"
  | "specialist"
  | "giant_slayer"
  | "grinder"
  | "all_rounder";

export interface Persona {
  key: PersonaKey;
  title: string;
  tagline: string;
  traits: PersonaKey[];
}
