import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Slides, WrappedStats } from "../../../pipeline/contracts/wrapped-stats";
import { SITE, theme } from "../theme";
import { Big, Card, CountUp, Rise, Slide, fmtDate, pct, useEnter } from "./common";

export type SlideProps<K extends keyof Slides> = {
  data: NonNullable<Slides[K]>;
  all: Slides;
  player: WrappedStats["player"];
  index: number;
  total: number;
};

const TC: Record<string, string> = { bullet: "bullet", blitz: "blitz", rapid: "rapid", daily: "daily" };

// 1 ---------------------------------------------------------------- intro
export const IntroSlide: React.FC<SlideProps<"intro">> = ({ data, player, index, total }) => (
  <Slide index={index} total={total} label={`@${player.username} · ${player.year}`}>
    <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>This year you played</Rise>
    <Big size={350} color={theme.accent} style={{ marginTop: 10, lineHeight: 0.95 }}>
      <CountUp to={data.games_played} delay={8} duration={36} />
    </Big>
    <Rise delay={14}><Big size={96}>games of chess.</Big></Rise>
    <div style={{ marginTop: 100, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 32 }}>
      <Rise delay={40}><Card><Big size={80}>{data.hours_played} h</Big><div style={{ marginTop: 10, fontSize: 35, color: theme.muted }}>at the board</div></Card></Rise>
      <Rise delay={48}><Card><Big size={80}>{data.days_played} days</Big><div style={{ marginTop: 10, fontSize: 35, color: theme.muted }}>with at least one game</div></Card></Rise>
    </div>
    <Rise delay={58} style={{ marginTop: 32 }}>
      <Card style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <div style={{ fontSize: 38, color: theme.soft }}>Busiest day · {fmtDate(data.busiest_day.date)}</div>
        <Big size={58} color={theme.blue}>{data.busiest_day.games} games</Big>
      </Card>
    </Rise>
  </Slide>
);

// 2 ---------------------------------------------------------------- formats + record
export const FormatsSlide: React.FC<SlideProps<"formats">> = ({ data, all, index, total }) => {
  const rec = all.record.overall;
  const colors = [theme.accent, theme.blue, theme.green, theme.muted];
  return (
    <Slide index={index} total={total} label="How you play">
      <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>Your format of choice</Rise>
      <Rise delay={8}><Big size={190} color={theme.accent} style={{ textTransform: "capitalize" }}>{TC[data.favourite_time_class]}</Big></Rise>
      <Rise delay={14} style={{ marginTop: 16, fontSize: 40, color: theme.soft }}>
        {pct(data.by_time_class[0].share)} of your games · mostly {data.favourite_time_control.label}
      </Rise>
      <div style={{ marginTop: 70, display: "flex", flexDirection: "column", gap: 26 }}>
        {data.by_time_class.map((t, i) => (
          <Bar key={t.time_class} label={t.time_class} value={t.games} share={t.share} color={colors[i]} delay={24 + i * 8} />
        ))}
      </div>
      <Rise delay={56} style={{ marginTop: 80 }}>
        <Card style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", textAlign: "center" }}>
          <div><Big size={84} color={theme.green}>{rec.wins}</Big><div style={{ fontSize: 33, color: theme.muted }}>wins</div></div>
          <div><Big size={84} color={theme.muted}>{rec.draws}</Big><div style={{ fontSize: 33, color: theme.muted }}>draws</div></div>
          <div><Big size={84} color={theme.orange}>{rec.losses}</Big><div style={{ fontSize: 33, color: theme.muted }}>losses</div></div>
        </Card>
      </Rise>
    </Slide>
  );
};

const Bar: React.FC<{ label: string; value: number; share: number; color: string; delay: number }> = ({ label, value, share, color, delay }) => {
  const t = useEnter(delay, 24);
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 38, marginBottom: 12 }}>
        <span style={{ textTransform: "capitalize" }}>{label}</span>
        <span style={{ color: theme.muted }}>{value} games</span>
      </div>
      <div style={{ height: 26, borderRadius: 13, background: theme.card }}>
        <div style={{ height: 26, borderRadius: 13, width: `${share * 100 * t}%`, background: color }} />
      </div>
    </div>
  );
};

// 3 ---------------------------------------------------------------- rating journey
export const RatingSlide: React.FC<SlideProps<"rating_journey">> = ({ data, index, total }) => {
  const hero = [...data.by_time_class].sort((a, b) => Math.abs(b.change) - Math.abs(a.change))[0];
  const others = data.by_time_class.filter((t) => t !== hero);
  const W = 930, H = 400;
  const rs = hero.series.map((p) => p.rating);
  const lo = Math.min(...rs) - 20, hi = Math.max(...rs) + 20;
  const pts = rs.map((r, i) => [(i / Math.max(rs.length - 1, 1)) * (W - 20) + 10, 10 + (1 - (r - lo) / (hi - lo)) * (H - 20)]);
  const reveal = useEnter(20, 45);
  const climbed = hero.change >= 0;
  return (
    <Slide index={index} total={total} label="Rating journey">
      <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>
        Your biggest {climbed ? "climb" : "swing"} was in {hero.time_class}
      </Rise>
      <div style={{ display: "flex", alignItems: "baseline", gap: 30 }}>
        <Big size={260} color={theme.accent}><CountUp to={hero.change} prefix="+" delay={8} duration={36} /></Big>
        <Rise delay={12} style={{ fontSize: 44, color: theme.soft }}>points</Rise>
      </div>
      <Rise delay={16} style={{ marginTop: 14, fontSize: 40, color: theme.soft }}>
        {hero.start_rating} → {hero.end_rating} · peak {hero.peak.rating} on {fmtDate(hero.peak.date)}
      </Rise>
      <div style={{ marginTop: 70, width: W, height: H, overflow: "hidden", clipPath: `inset(0 ${(1 - reveal) * 100}% 0 0)` }}>
        <svg width={W} height={H}>
          <line x1={0} y1={H - 2} x2={W} y2={H - 2} stroke={theme.line} strokeWidth={3} />
          <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke={theme.accent} strokeWidth={9} strokeLinejoin="round" strokeLinecap="round" />
          <circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r={16} fill={theme.accent} />
        </svg>
      </div>
      <div style={{ marginTop: 70, display: "flex", flexDirection: "column", gap: 24 }}>
        {others.map((t, i) => (
          <Rise key={t.time_class} delay={60 + i * 8}>
            <Card style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", padding: "34px 40px" }}>
              <div style={{ fontSize: 38 }}><span style={{ textTransform: "capitalize" }}>{t.time_class}</span> <span style={{ color: theme.muted }}>· {t.games} games</span></div>
              <Big size={46} color={t.change >= 0 ? theme.blue : theme.muted}>
                {t.start_rating} → {t.end_rating} · {t.change >= 0 ? "+" : "−"}{Math.abs(t.change)}
              </Big>
            </Card>
          </Rise>
        ))}
      </div>
    </Slide>
  );
};

// 4 ---------------------------------------------------------------- openings
export const OpeningsSlide: React.FC<SlideProps<"signature_openings">> = ({ data, all, index, total }) => {
  const hero = data.as_black ?? data.as_white!;
  const heroSide = data.as_black ? "Black" : "White";
  const bw = all.best_and_worst_openings;
  const rows = [
    data.as_black && data.as_white ? { tag: "As White · most played", o: data.as_white, color: theme.blue, bar: false } : null,
    bw ? { tag: "Best weapon", o: bw.best, color: theme.green, bar: true } : null,
    bw ? { tag: "Needs work", o: bw.worst, color: theme.orange, bar: true } : null,
  ].filter(Boolean) as { tag: string; o: NonNullable<typeof hero>; color: string; bar: boolean }[];
  const variation = hero.top_line.includes(":") ? hero.top_line.split(":")[1].trim() : null;
  return (
    <Slide index={index} total={total} label="Your openings">
      <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>As {heroSide}, you lived in the</Rise>
      <Rise delay={8}><Big size={124} color={theme.accent} style={{ lineHeight: 1.02 }}>{hero.family}</Big></Rise>
      <Rise delay={14} style={{ marginTop: 20, fontSize: 40, color: theme.soft }}>
        {hero.games} games{variation ? ` · mostly the ${variation}` : ""}
      </Rise>
      <div style={{ marginTop: 60, display: "flex", flexDirection: "column", gap: 30 }}>
        {rows.map((r, i) => (
          <OpeningRow key={r.tag} {...r} delay={26 + i * 10} />
        ))}
      </div>
      {bw && hero.win_rate != null && hero.win_rate < 0.5 && (
        <Rise delay={64} style={{ marginTop: 44, fontSize: 38, color: theme.soft }}>
          Your {hero.family.split(" ")[0]} wins {pct(hero.win_rate)} of the time. Worth a look.
        </Rise>
      )}
    </Slide>
  );
};

const OpeningRow: React.FC<{ tag: string; o: { family: string; games: number; win_rate: number | null }; color: string; bar: boolean; delay: number }> = ({
  tag, o, color, bar, delay,
}) => {
  const t = useEnter(delay + 6, 24);
  return (
    <Rise delay={delay}>
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 34, color: theme.muted }}><span>{tag}</span><span>{o.games} games</span></div>
        <div style={{ marginTop: 14, display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
          <Big size={58}>{o.family}</Big>
          <Big size={58} color={color}>{pct(o.win_rate)}</Big>
        </div>
        {bar && (
          <div style={{ marginTop: 24, height: 16, borderRadius: 8, background: "#2A2C34" }}>
            <div style={{ height: 16, borderRadius: 8, width: `${(o.win_rate ?? 0) * 100 * t}%`, background: color }} />
          </div>
        )}
      </Card>
    </Rise>
  );
};

// 5 ---------------------------------------------------------------- when you play
export const WhenSlide: React.FC<SlideProps<"when_you_play">> = ({ data, index, total }) => {
  const max = Math.max(...data.games_by_hour, 1);
  const hourLabel = (h: number) => `${((h + 11) % 12) + 1}${h < 12 ? "am" : "pm"}`;
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const owl = data.night_owl_share >= 0.4;
  return (
    <Slide index={index} total={total} label="When you play">
      <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>{owl ? "A true night owl. Peak hour:" : "Your peak hour"}</Rise>
      <Rise delay={8}><Big size={220} color={theme.accent}>{hourLabel(data.favourite_hour)}</Big></Rise>
      <Rise delay={14} style={{ marginTop: 14, fontSize: 40, color: theme.soft }}>
        {days[data.favourite_weekday - 1]}s are your day · {pct(data.night_owl_share)} after 10pm
      </Rise>
      <div style={{ height: 420, display: "flex", alignItems: "flex-end", gap: 8 }}>
        {data.games_by_hour.map((n, h) => (
          <HourBar key={h} h={(n / max) * 400} delay={24 + h} hot={h === data.favourite_hour} />
        ))}
      </div>
      <div style={{ marginTop: 14, display: "flex", justifyContent: "space-between", fontSize: 30, color: theme.muted }}>
        <span>12am</span><span>6am</span><span>12pm</span><span>6pm</span><span>11pm</span>
      </div>
      {data.best_hour && (
        <Rise delay={60} style={{ marginTop: 60 }}>
          <Card style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
            <div style={{ fontSize: 38, color: theme.soft }}>You win most at {hourLabel(data.best_hour.hour)}</div>
            <Big size={58} color={theme.green}>{pct(data.best_hour.win_rate)}</Big>
          </Card>
        </Rise>
      )}
    </Slide>
  );
};

const HourBar: React.FC<{ h: number; delay: number; hot: boolean }> = ({ h, delay, hot }) => {
  const t = useEnter(delay, 18);
  return <div style={{ flex: 1, height: Math.max(h * t, 4), borderRadius: 8, background: hot ? theme.accent : theme.line }} />;
};

// 6 ---------------------------------------------------------------- giant slayer
export const GLYPH: Record<string, string> ={ k: "♚", q: "♛", r: "♜", b: "♝", n: "♞", p: "♟" };

export const Board: React.FC<{ fen: string; flip: boolean; size: number; delay?: number }> = ({ fen, flip, size, delay = 0 }) => {
  const frame = useCurrentFrame();
  const cells: (string | null)[] = [];
  fen.split(" ")[0].split("/").forEach((row) => {
    for (const ch of row) {
      if (/\d/.test(ch)) for (let i = 0; i < +ch; i++) cells.push(null);
      else cells.push(ch);
    }
  });
  const order = flip ? [...cells].reverse() : cells;
  const sq = size / 8;
  return (
    <div style={{ width: size, height: size, display: "grid", gridTemplateColumns: "repeat(8, 1fr)", gridTemplateRows: "repeat(8, 1fr)", borderRadius: 24, overflow: "hidden" }}>
      {order.map((p, i) => {
        const r = Math.floor(i / 8), c = i % 8;
        const appear = interpolate(frame, [delay + (r + c) * 1.2, delay + (r + c) * 1.2 + 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        return (
          <div key={i} style={{ background: (r + c) % 2 === 0 ? "#E9E4D8" : "#8A93A8", display: "flex", alignItems: "center", justifyContent: "center" }}>
            {p && (
              <span style={{ fontSize: sq * 0.78, lineHeight: 1, opacity: appear, transform: `scale(${0.6 + 0.4 * appear})`, color: p === p.toUpperCase() ? "#FFFFFF" : "#15161A", WebkitTextStroke: p === p.toUpperCase() ? "1.5px #15161A" : undefined }}>
                {GLYPH[p.toLowerCase()]}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
};

export const GiantSlayerSlide: React.FC<SlideProps<"giant_slayer">> = ({ data, index, total }) => (
  <Slide index={index} total={total} label="Giant slayer">
    <Rise delay={4} style={{ marginTop: 90, fontSize: 48, color: theme.soft }}>Your biggest upset</Rise>
    <div style={{ display: "flex", alignItems: "baseline", gap: 26 }}>
      <Big size={210} color={theme.accent}><CountUp to={data.rating_gap} prefix="+" delay={8} duration={30} /></Big>
      <Rise delay={12} style={{ fontSize: 44, color: theme.soft }}>rating gap</Rise>
    </div>
    <Rise delay={16} style={{ marginTop: 16, fontSize: 40, lineHeight: 1.4, color: theme.soft }}>
      You ({data.rating}) beat {data.opponent} ({data.opponent_rating}) with {data.color === "white" ? "White" : "Black"} in {data.time_class}, {fmtDate(data.date)}.
    </Rise>
    <div style={{ marginTop: 56 }}>
      <Board fen={data.final_fen} flip={data.color === "black"} size={930} delay={24} />
    </div>
  </Slide>
);

// 7 ---------------------------------------------------------------- how games end + clutch
export const EndingsSlide: React.FC<SlideProps<"how_games_end">> = ({ data, all, index, total }) => {
  const w = data.wins_by;
  const rows = [
    { k: "Checkmate", n: w.checkmate, c: theme.accent },
    { k: "Resignation", n: w.resignation, c: theme.blue },
    { k: "On time", n: w.timeout, c: theme.green },
    { k: "Abandoned", n: w.abandonment, c: theme.muted },
  ];
  const max = Math.max(...rows.map((r) => r.n), 1);
  const clutch = all.clutch;
  return (
    <Slide index={index} total={total} label="How you win">
      <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>You flagged</Rise>
      <div style={{ display: "flex", alignItems: "baseline", gap: 26 }}>
        <Big size={260} color={theme.accent}><CountUp to={w.timeout} delay={8} duration={30} /></Big>
        <Rise delay={12} style={{ fontSize: 44, color: theme.soft }}>opponents</Rise>
      </div>
      <div style={{ marginTop: 70, display: "flex", flexDirection: "column", gap: 26 }}>
        {rows.map((r, i) => (
          <EndRow key={r.k} {...r} max={max} delay={22 + i * 8} />
        ))}
      </div>
      {clutch && (
        <div style={{ marginTop: 70, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 32 }}>
          <Rise delay={60}><Card><Big size={84}>{clutch.clutch_wins}</Big><div style={{ marginTop: 10, fontSize: 34, color: theme.muted }}>wins with under {clutch.clutch_seconds}s left</div></Card></Rise>
          {clutch.fastest_checkmate && (
            <Rise delay={68}><Card><Big size={84}>{clutch.fastest_checkmate.moves} moves</Big><div style={{ marginTop: 10, fontSize: 34, color: theme.muted }}>your fastest checkmate</div></Card></Rise>
          )}
        </div>
      )}
    </Slide>
  );
};

const EndRow: React.FC<{ k: string; n: number; c: string; max: number; delay: number }> = ({ k, n, c, max, delay }) => {
  const t = useEnter(delay, 24);
  return (
    <div style={{ display: "grid", gridTemplateColumns: "280px 1fr 110px", alignItems: "center", gap: 24, fontSize: 38 }}>
      <span>{k}</span>
      <div style={{ height: 30, borderRadius: 15, background: theme.card }}>
        <div style={{ height: 30, borderRadius: 15, width: `${(n / max) * 100 * t}%`, background: c }} />
      </div>
      <span style={{ textAlign: "right", color: theme.muted }}>{n}</span>
    </div>
  );
};

// 8 ---------------------------------------------------------------- persona
export const PersonaSlide: React.FC<SlideProps<"persona">> = ({ data, all, player, index, total }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame: frame - 6, fps, config: { damping: 12, mass: 0.8 } });
  const rating = all.rating_journey
    ? [...all.rating_journey.by_time_class].sort((a, b) => Math.abs(b.change) - Math.abs(a.change))[0]
    : null;
  const sig = all.signature_openings?.as_black ?? all.signature_openings?.as_white;
  const tiles = [
    { v: String(all.intro.games_played), l: "games" },
    { v: pct(all.record.overall.win_rate), l: "win rate" },
    rating ? { v: `${rating.change >= 0 ? "+" : "−"}${Math.abs(rating.change)}`, l: `${rating.time_class} rating` } : null,
    all.how_games_end ? { v: String(all.how_games_end.wins_by.timeout), l: "opponents flagged" } : null,
  ].filter(Boolean) as { v: string; l: string }[];
  return (
    <Slide index={index} total={total} label={`@${player.username} · Chess Wrapped ${player.year}`} bg={theme.accent} dark={false}>
      <Rise delay={2} style={{ fontSize: 48, fontWeight: 500 }}>Your chess persona</Rise>
      <div style={{ transform: `scale(${0.85 + 0.15 * pop})`, transformOrigin: "left center", opacity: Math.min(pop * 1.4, 1) }}>
        <Big size={156} style={{ lineHeight: 0.98 }}>{data.title}</Big>
      </div>
      <Rise delay={16} style={{ marginTop: 26, fontSize: 48 }}>{data.tagline}</Rise>
      <div style={{ marginTop: 80, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 26 }}>
        {tiles.map((t, i) => (
          <Rise key={t.l} delay={30 + i * 6}>
            <div style={{ background: theme.bg, color: theme.text, borderRadius: 36, padding: "36px 42px" }}>
              <Big size={76}>{t.v}</Big>
              <div style={{ marginTop: 8, fontSize: 34, color: theme.muted }}>{t.l}</div>
            </div>
          </Rise>
        ))}
      </div>
      {sig && (
        <Rise delay={58} style={{ marginTop: 26 }}>
          <div style={{ background: theme.bg, color: theme.text, borderRadius: 36, padding: "36px 42px", display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
            <div style={{ fontSize: 34, color: theme.muted }}>Signature opening</div>
            <Big size={50}>{sig.family}</Big>
          </div>
        </Rise>
      )}
      <Rise delay={70} style={{ marginTop: 90, fontSize: 34, textAlign: "center" }}>{SITE} · not affiliated with Chess.com</Rise>
    </Slide>
  );
};
