// Slides added with contract 1.1.0: progress, streaks, opponents, checkmate signature.
// Same shell and motion as slides.tsx. Each half of a two-part slide hides on its
// own when its field is null; Wrapped.tsx skips the slide when both halves are null.
import React from "react";
import type { Color, Opening, Piece } from "../../../pipeline/contracts/wrapped-stats";
import { theme } from "../theme";
import { Big, Card, CountUp, Rise, Slide, fmtDate, pct, useEnter } from "./common";
import { GLYPH, type SlideProps } from "./slides";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const monthName = (ym: string) => MONTHS[Number(ym.slice(5, 7)) - 1];
const signed = (n: number) => `${n >= 0 ? "+" : "−"}${Math.abs(n)}`;
const points = (gain: number) => Math.round(Math.abs(gain) * 100);

/** A labelled 0-1 bar that grows in. */
const RateBar: React.FC<{ label: string; value: number; color: string; delay: number; note?: string }> = ({ label, value, color, delay, note }) => {
  const t = useEnter(delay, 24);
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", fontSize: 36, marginBottom: 12 }}>
        <span style={{ color: theme.soft }}>{label}{note && <span style={{ color: theme.muted }}> · {note}</span>}</span>
        <Big size={52} color={color}>{pct(value)}</Big>
      </div>
      <div style={{ height: 22, borderRadius: 11, background: "#2A2C34" }}>
        <div style={{ height: 22, borderRadius: 11, width: `${value * 100 * t}%`, background: color }} />
      </div>
    </div>
  );
};

// 4 ---------------------------------------------------------------- progress
export const ProgressSlide: React.FC<SlideProps<"progress">> = ({ data, index, total }) => {
  const bm = data.best_month;
  const mio = data.most_improved_opening;
  const sharpest = bm?.by_win_rate;
  const halves = mio && (
    <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
      <RateBar label={`Before ${fmtDate(mio.split_date)}`} note={`${mio.first_half.games} games`} value={mio.first_half.win_rate} color={theme.muted} delay={bm ? 60 : 26} />
      <RateBar label="After" note={`${mio.second_half.games} games`} value={mio.second_half.win_rate} color={theme.green} delay={bm ? 68 : 34} />
    </div>
  );
  return (
    <Slide index={index} total={total} label="Your progress">
      {bm ? (
        <>
          <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>Your best {bm.time_class} month</Rise>
          <Rise delay={8}><Big size={190} color={theme.accent}>{monthName(bm.by_rating.month)}</Big></Rise>
          <div style={{ marginTop: 18, display: "flex", alignItems: "baseline", gap: 24 }}>
            <Big size={110}><CountUp to={bm.by_rating.rating_gain} prefix="+" delay={12} duration={30} /></Big>
            <Rise delay={16} style={{ fontSize: 40, color: theme.soft }}>
              points · {pct(bm.by_rating.win_rate)} wins in {bm.by_rating.games} games
            </Rise>
          </div>
          {sharpest && (
            <Rise delay={34} style={{ marginTop: 50 }}>
              <Card style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                <div style={{ fontSize: 38, color: theme.soft }}>
                  {sharpest.month === bm.by_rating.month
                    ? "Also your best win rate"
                    : `Best win rate · ${monthName(sharpest.month)}`}
                </div>
                <Big size={58} color={theme.blue}>{pct(sharpest.win_rate)}</Big>
              </Card>
            </Rise>
          )}
          {mio && (
            <Rise delay={50} style={{ marginTop: 32 }}>
              <Card>
                <div style={{ fontSize: 34, color: theme.muted }}>Most improved opening</div>
                <div style={{ marginTop: 14, marginBottom: 30, display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 24 }}>
                  <Big size={58} style={{ lineHeight: 1.05 }}>{mio.family}</Big>
                  <Big size={58} color={theme.green}>+{points(mio.gain)} pts</Big>
                </div>
                {halves}
              </Card>
            </Rise>
          )}
        </>
      ) : (
        mio && (
          <>
            <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>Your most improved opening</Rise>
            <Rise delay={8}><Big size={124} color={theme.accent} style={{ lineHeight: 1.02 }}>{mio.family}</Big></Rise>
            <Rise delay={14} style={{ marginTop: 20, fontSize: 40, color: theme.soft }}>
              {signed(points(mio.gain))} points of win rate after {fmtDate(mio.split_date)}
            </Rise>
            <Rise delay={22} style={{ marginTop: 60 }}><Card>{halves}</Card></Rise>
          </>
        )
      )}
    </Slide>
  );
};

// 5, 6 ------------------------------------------------------------ openings, one page per colour
export const ColorOpeningsSlide: React.FC<SlideProps<"openings_by_color"> & { color: Color }> = ({ data, all, color, index, total }) => {
  const side = data[color]!;
  const name = color === "white" ? "White" : "Black";
  const sig = all.signature_openings?.[color === "white" ? "as_white" : "as_black"];
  return (
    <Slide index={index} total={total} label={`Your openings · ${name}`}>
      {sig ? (
        <>
          <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>As {name}, you lived in the</Rise>
          <Rise delay={8}><Big size={100} color={theme.accent} style={{ lineHeight: 1.04 }}>{sig.family}</Big></Rise>
          <Rise delay={14} style={{ marginTop: 16, fontSize: 40, color: theme.soft }}>{sig.games} games · {pct(sig.win_rate)} wins</Rise>
        </>
      ) : (
        <Rise delay={4}><Big size={100} color={theme.accent}>As {name}</Big></Rise>
      )}
      <OpeningList title="Where you win most" items={side.best} color={theme.green} delay={22} />
      <OpeningList title="Where you struggle" items={side.worst} color={theme.orange} delay={46} />
    </Slide>
  );
};

const OpeningList: React.FC<{ title: string; items: Opening[]; color: string; delay: number }> = ({ title, items, color, delay }) => (
  <div style={{ marginTop: 64 }}>
    <Rise delay={delay} style={{ fontSize: 34, fontWeight: 600, letterSpacing: "0.06em", textTransform: "uppercase", color }}>{title}</Rise>
    <div style={{ marginTop: 22, display: "flex", flexDirection: "column", gap: 26 }}>
      {items.map((o, i) => <OpeningLine key={o.family} o={o} color={color} delay={delay + 4 + i * 6} />)}
    </div>
  </div>
);

const OpeningLine: React.FC<{ o: Opening; color: string; delay: number }> = ({ o, color, delay }) => {
  const t = useEnter(delay + 6, 24);
  return (
    <Rise delay={delay}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 24 }}>
        <div style={{ minWidth: 0 }}>
          <span style={{ fontFamily: theme.display, fontWeight: 700, fontSize: 46 }}>{o.family}</span>
          <span style={{ marginLeft: 16, fontSize: 30, color: theme.muted }}>{o.games} games</span>
        </div>
        <Big size={50} color={color}>{pct(o.win_rate)}</Big>
      </div>
      <div style={{ marginTop: 12, height: 14, borderRadius: 7, background: theme.card }}>
        <div style={{ height: 14, borderRadius: 7, width: `${(o.win_rate ?? 0) * 100 * t}%`, background: color }} />
      </div>
    </Rise>
  );
};

// 7 ---------------------------------------------------------------- streaks + tilt
export const showStreaks = (d: SlideProps<"streaks">["data"]) => d.longest_win_streak != null || d.tilt != null;

export const StreaksSlide: React.FC<SlideProps<"streaks">> = ({ data, index, total }) => {
  const s = data.longest_win_streak;
  const tilt = data.tilt;
  const gap = tilt ? points(tilt.tilt_gap) : 0;
  const line = !tilt ? null
    : gap === 0 ? { head: "Steady.", body: "A loss doesn't change how you play the next game." }
    : tilt.tilt_gap > 0 ? { head: "Losses linger.", body: `Right after a loss you win ${gap} points less often. Take a breath before the rematch.` }
    : { head: "You bounce back.", body: `Right after a loss you win ${gap} points more often. Losing just makes you sharper.` };
  const when = s && (s.start_date === s.end_date ? `on ${fmtDate(s.start_date)}` : `${fmtDate(s.start_date)} – ${fmtDate(s.end_date)}`);
  const tiltDelay = s ? 40 : 4;
  return (
    <Slide index={index} total={total} label="Streaks">
      {s && (
        <>
          <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>Your longest win streak</Rise>
          <div style={{ display: "flex", alignItems: "baseline", gap: 30 }}>
            <Big size={300} color={theme.accent}><CountUp to={s.length} delay={8} duration={30} /></Big>
            <Rise delay={12}><Big size={72}>wins in a row</Big></Rise>
          </div>
          <Rise delay={16} style={{ marginTop: 14, fontSize: 40, color: theme.soft }}>{when}</Rise>
        </>
      )}
      {tilt && line && (
        <Rise delay={tiltDelay} style={{ marginTop: s ? 80 : 0 }}>
          <Card>
            <Big size={s ? 64 : 96} color={tilt.tilt_gap > 0 ? theme.orange : theme.green}>{line.head}</Big>
            <div style={{ marginTop: 16, fontSize: 36, lineHeight: 1.35, color: theme.soft }}>{line.body}</div>
            <div style={{ marginTop: 34, display: "flex", flexDirection: "column", gap: 22 }}>
              <RateBar label="After a win" note={`${tilt.games_after_win} games`} value={tilt.win_rate_after_win} color={theme.blue} delay={tiltDelay + 10} />
              <RateBar label="After a loss" note={`${tilt.games_after_loss} games`} value={tilt.win_rate_after_loss}
                color={tilt.tilt_gap > 0 ? theme.orange : theme.green} delay={tiltDelay + 18} />
            </div>
          </Card>
        </Rise>
      )}
    </Slide>
  );
};

// 8 ---------------------------------------------------------------- opponents + rival
export const OpponentsSlide: React.FC<SlideProps<"opponents">> = ({ data, all, index, total }) => {
  const rival = all.rival;
  return (
    <Slide index={index} total={total} label="Your opponents">
      <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>You sat across from</Rise>
      <Big size={300} color={theme.accent} style={{ marginTop: 10, lineHeight: 0.95 }}>
        <CountUp to={data.distinct_opponents} delay={8} duration={36} />
      </Big>
      <Rise delay={14}><Big size={96}>different players.</Big></Rise>
      <Rise delay={22} style={{ marginTop: 26, fontSize: 40, lineHeight: 1.35, color: theme.soft }}>
        <div>{pct(data.one_off_share)} of your games were one-offs.</div>
        {data.repeat_opponents > 0 && (
          <div>{data.repeat_opponents === 1 ? "One player" : `${data.repeat_opponents} players`} came back for more.</div>
        )}
      </Rise>
      {rival && (
        <Rise delay={44} style={{ marginTop: 80 }}>
          <Card>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 34, color: theme.muted }}>
              <span>Your rival</span><span>{rival.games} games</span>
            </div>
            <Big size={76} color={theme.blue} style={{ marginTop: 14, overflowWrap: "anywhere" }}>{rival.opponent}</Big>
            <div style={{ marginTop: 34, display: "grid", gridTemplateColumns: "1fr 1fr 1fr", textAlign: "center" }}>
              <div><Big size={84} color={theme.green}>{rival.wins}</Big><div style={{ fontSize: 33, color: theme.muted }}>wins</div></div>
              <div><Big size={84} color={theme.muted}>{rival.draws}</Big><div style={{ fontSize: 33, color: theme.muted }}>draws</div></div>
              <div><Big size={84} color={theme.orange}>{rival.losses}</Big><div style={{ fontSize: 33, color: theme.muted }}>losses</div></div>
            </div>
          </Card>
        </Rise>
      )}
    </Slide>
  );
};

// 11 --------------------------------------------------------------- checkmate signature
const PIECE_ORDER: Piece[] = ["queen", "rook", "bishop", "knight", "pawn", "king"];
const PIECE_GLYPH: Record<Piece, string> = {
  king: GLYPH.k, queen: GLYPH.q, rook: GLYPH.r, bishop: GLYPH.b, knight: GLYPH.n, pawn: GLYPH.p,
};

export const CheckmateSlide: React.FC<SlideProps<"checkmate_signature">> = ({ data, index, total }) => {
  const rows = [...PIECE_ORDER].sort((a, b) => data.by_piece[b] - data.by_piece[a]); // stable: ties keep PIECE_ORDER
  const max = Math.max(data.by_piece[data.top_piece], 1);
  const share = data.by_piece[data.top_piece] / data.total;
  return (
    <Slide index={index} total={total} label="Your checkmates">
      <Rise delay={4} style={{ fontSize: 48, color: theme.soft }}>
        <CountUp to={data.total} delay={4} duration={24} /> checkmates this year
      </Rise>
      <div style={{ marginTop: 20, display: "flex", alignItems: "center", gap: 36 }}>
        <Rise delay={8}><div style={{ fontSize: 230, lineHeight: 1, color: theme.accent }}>{PIECE_GLYPH[data.top_piece]}</div></Rise>
        <Rise delay={12}><Big size={112} style={{ lineHeight: 1.02 }}>Your <span style={{ color: theme.accent }}>{data.top_piece}</span> is your closer.</Big></Rise>
      </div>
      <Rise delay={18} style={{ marginTop: 20, fontSize: 40, color: theme.soft }}>
        {pct(share)} of your mates came from it.
      </Rise>
      <div style={{ marginTop: 64, display: "flex", flexDirection: "column", gap: 22 }}>
        {rows.map((p, i) => (
          <PieceRow key={p} piece={p} n={data.by_piece[p]} max={max} top={p === data.top_piece} delay={28 + i * 7} />
        ))}
      </div>
    </Slide>
  );
};

const PieceRow: React.FC<{ piece: Piece; n: number; max: number; top: boolean; delay: number }> = ({ piece, n, max, top, delay }) => {
  const t = useEnter(delay, 24);
  return (
    <div style={{ display: "grid", gridTemplateColumns: "70px 200px 1fr 90px", alignItems: "center", gap: 20, fontSize: 38, opacity: Math.min(t * 2, 1) }}>
      <span style={{ fontSize: 60, lineHeight: 1, color: top ? theme.accent : theme.soft }}>{PIECE_GLYPH[piece]}</span>
      <span style={{ textTransform: "capitalize", color: n ? theme.text : theme.muted }}>{piece}</span>
      <div style={{ height: 30, borderRadius: 15, background: theme.card }}>
        <div style={{ height: 30, borderRadius: 15, width: `${(n / max) * 100 * t}%`, background: top ? theme.accent : theme.blue }} />
      </div>
      <span style={{ textAlign: "right", color: theme.muted }}>{n}</span>
    </div>
  );
};
