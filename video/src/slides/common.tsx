import React from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { theme } from "../theme";

/** 0 -> 1 over `duration` frames, starting at `delay`. */
export const useEnter = (delay = 0, duration = 18) => {
  const frame = useCurrentFrame();
  return interpolate(frame, [delay, delay + duration], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
};

/** A number that counts up from 0. */
export const CountUp: React.FC<{ to: number; delay?: number; duration?: number; decimals?: number; prefix?: string; suffix?: string }> = ({
  to, delay = 0, duration = 30, decimals = 0, prefix = "", suffix = "",
}) => {
  const t = useEnter(delay, duration);
  const v = to * t;
  const sign = to < 0 ? "−" : prefix;
  return <>{sign}{Math.abs(v).toFixed(decimals)}{suffix}</>;
};

/** Fades and lifts children in. */
export const Rise: React.FC<{ delay?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ delay = 0, children, style }) => {
  const t = useEnter(delay);
  return <div style={{ opacity: t, transform: `translateY(${(1 - t) * 40}px)`, ...style }}>{children}</div>;
};

/** Slide shell: background, story progress bar, label, fade out at the end. */
export const Slide: React.FC<{
  index: number; total: number; label: string; children: React.ReactNode; bg?: string; dark?: boolean;
}> = ({ index, total, label, children, bg = theme.bg, dark = true }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const fadeOut = interpolate(frame, [durationInFrames - 10, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  });
  const fg = dark ? theme.text : theme.ink;
  const progress = interpolate(frame, [0, durationInFrames], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: bg, color: fg, fontFamily: theme.body }}>
      <AbsoluteFill style={{ opacity: fadeOut, padding: "54px 75px 85px", display: "flex", flexDirection: "column" }}>
        <div style={{ display: "flex", gap: 10 }}>
          {Array.from({ length: total }, (_, i) => (
            <div key={i} style={{ flex: 1, height: 8, borderRadius: 4, background: dark ? theme.line : "rgba(16,17,20,0.25)", overflow: "hidden" }}>
              <div style={{ height: 8, width: `${i < index ? 100 : i === index ? progress * 100 : 0}%`, background: fg }} />
            </div>
          ))}
        </div>
        <div style={{ marginTop: 38, fontSize: 35, color: dark ? theme.muted : fg, fontWeight: 500 }}>{label}</div>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", paddingBottom: 70 }}>{children}</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const Card: React.FC<{ children: React.ReactNode; style?: React.CSSProperties }> = ({ children, style }) => (
  <div style={{ background: theme.card, borderRadius: 36, padding: "40px 44px", ...style }}>{children}</div>
);

export const Big: React.FC<{ children: React.ReactNode; size?: number; color?: string; style?: React.CSSProperties }> = ({
  children, size = 120, color, style,
}) => (
  <div style={{ fontFamily: theme.display, fontWeight: 700, fontSize: size, lineHeight: 1, letterSpacing: "-0.03em", color, ...style }}>
    {children}
  </div>
);

export const pct = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(x * 100)}%`);

export const fmtDate = (iso: string) =>
  new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" });
