import { useEffect, useRef, useState } from "react";
import { ApiError, fetchVideo } from "../api";
import { defaultYear } from "../rules";

// The Wrapped as an MP4, made on demand by the render service (render/).
// POST /api/video answers 202 while it renders (~40 s) and 200 with a signed
// link (1 hour) once the file is in the bucket; we poll the same call.
//
// On phones that can share files (navigator.canShare), the file is fetched
// once it's ready, so "Share video" opens the share sheet straight away: the
// share sheet needs a tap, and a tap can't wait for a download.

const POLL_MS = 4000;
const GIVE_UP_MS = 6 * 60_000;
const LINK_FRESH_MS = 50 * 60_000; // signed links last an hour

type State =
  | { kind: "idle" }
  | { kind: "rendering"; since: number; expected: number }
  | { kind: "ready"; url: string; filename: string; at: number; file: File | null }
  | { kind: "error"; message: string };

const canShareFiles = (): boolean => {
  try {
    return !!navigator.canShare?.({ files: [new File([""], "x.mp4", { type: "video/mp4" })] });
  } catch {
    return false;
  }
};

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const id = window.setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      window.clearTimeout(id);
      reject(new DOMException("aborted", "AbortError"));
    });
  });

export function VideoActions({ username, year }: { username: string; year: number }) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const inflight = useRef<AbortController | null>(null);
  useEffect(() => () => inflight.current?.abort(), []);

  const make = async () => {
    inflight.current?.abort();
    const ctrl = new AbortController();
    inflight.current = ctrl;
    const since = Date.now();
    try {
      for (;;) {
        const v = await fetchVideo(username, year, ctrl.signal);
        if (v.status === "ready") {
          let file: File | null = null;
          if (canShareFiles()) {
            const blob = await fetch(v.url, { signal: ctrl.signal }).then((r) => (r.ok ? r.blob() : null)).catch(() => null);
            if (blob) file = new File([blob], v.filename, { type: "video/mp4" });
          }
          setState({ kind: "ready", url: v.url, filename: v.filename, at: Date.now(), file });
          return;
        }
        if (Date.now() - since > GIVE_UP_MS) {
          setState({ kind: "error", message: "The video is taking longer than usual. Try again in a minute." });
          return;
        }
        setState({ kind: "rendering", since, expected: v.expected_seconds });
        await wait(POLL_MS, ctrl.signal);
      }
    } catch (e) {
      if (ctrl.signal.aborted) return;
      setState({ kind: "error", message: e instanceof ApiError ? e.message : "Something went wrong. Try again." });
    }
  };

  const shareVideo = async (file: File) => {
    try {
      await navigator.share({ files: [file], title: `My ${year} in chess` });
    } catch {
      // closed the share sheet, or the browser said no: nothing to report
    }
  };

  return (
    <div className="video-actions">
      {state.kind === "idle" && (
        <button type="button" className="btn primary" onClick={make}>Download the video</button>
      )}
      {state.kind === "rendering" && <Rendering since={state.since} expected={state.expected} />}
      {state.kind === "ready" && (
        <div className="inline">
          {state.file && (
            <button type="button" className="btn primary grow" onClick={() => shareVideo(state.file!)}>Share video</button>
          )}
          <a
            className={`btn ${state.file ? "outline" : "primary"} grow`}
            href={state.url}
            download={state.filename}
            onClick={(e) => {
              if (Date.now() - state.at > LINK_FRESH_MS) {
                e.preventDefault(); // the signed link has expired: get a new one
                void make();
              }
            }}
          >
            {state.file ? "Save" : "Download MP4"}
          </a>
        </div>
      )}
      {state.kind === "error" && (
        <>
          <p className="problem" role="alert">{state.message}</p>
          <button type="button" className="btn primary" onClick={make}>Try again</button>
        </>
      )}
      <ShareLink username={username} year={year} />
    </div>
  );
}

function Rendering({ since, expected }: { since: number; expected: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(id);
  }, []);
  // An estimate, not a measurement: it eases towards 95% and waits there.
  const pct = Math.round(95 * (1 - Math.exp(-((now - since) / 1000) / (expected / 2))));
  return (
    <div className="rendering" role="status">
      <div className="rendering-label">
        <span>Making your video…</span>
        <span>{pct}%</span>
      </div>
      <div className="bar"><div className="bar-fill" style={{ width: `${pct}%` }} /></div>
      <p className="fine">About a minute. Keep this page open.</p>
    </div>
  );
}

/** The page link, through the share sheet where there is one, else copied. */
function ShareLink({ username, year }: { username: string; year: number }) {
  const [copied, setCopied] = useState(false);
  const url = `${window.location.origin}/?u=${encodeURIComponent(username)}${year !== defaultYear() ? `&y=${year}` : ""}`;

  const share = async () => {
    if (navigator.share) {
      try {
        await navigator.share({ title: `@${username}'s ${year} in chess`, url });
      } catch {
        /* closed */
      }
      return;
    }
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt("Copy this link", url);
    }
  };

  return (
    <button type="button" className="btn outline" onClick={share} aria-live="polite">
      {copied ? "Link copied" : "Share the link"}
    </button>
  );
}
