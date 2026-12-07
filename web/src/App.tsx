import { useCallback, useEffect, useRef, useState } from "react";
import type { WrappedStats } from "../../pipeline/contracts/wrapped-stats";
import { ApiError, fetchWrapped, subscribe } from "./api";
import type { SubscribeState } from "./components/Subscribe";
import { defaultYear } from "./rules";
import { Empty } from "./screens/Empty";
import { Landing, type LandingSubmit } from "./screens/Landing";
import { Loading } from "./screens/Loading";
import { Result, loadPlayer } from "./screens/Result";

type Screen =
  | { name: "landing"; username?: string; email?: string | null; error?: string }
  | { name: "loading"; username: string; year: number }
  | { name: "result"; stats: WrappedStats }
  | { name: "empty"; stats: WrappedStats };

// The address bar carries the username (?u=rhythmbear1, &y=2025 for last year),
// so a refresh or a shared link opens the same Wrapped.
const readUrl = () => {
  const q = new URLSearchParams(window.location.search);
  const year = Number(q.get("y")) || undefined;
  return { username: q.get("u")?.trim().toLowerCase() || undefined, year };
};
const writeUrl = (username?: string, year?: number) => {
  const q = new URLSearchParams();
  if (username) q.set("u", username);
  if (username && year && year !== defaultYear()) q.set("y", String(year));
  const url = q.size ? `?${q}` : window.location.pathname;
  if (url !== window.location.search) window.history.pushState(null, "", url);
};

export function App() {
  const [screen, setScreen] = useState<Screen>({ name: "landing" });
  const [sub, setSub] = useState<SubscribeState>({ kind: "idle" });
  const [askedToSubscribe, setAskedToSubscribe] = useState(false);
  const inflight = useRef<AbortController | null>(null);

  const startSubscribe = useCallback((username: string, email: string) => {
    setSub({ kind: "sending", email });
    subscribe(username, email)
      .then(() => setSub({ kind: "sent", email }))
      .catch((e: unknown) =>
        setSub({ kind: "error", email, message: e instanceof ApiError ? e.message : "Something went wrong. Try again." }),
      );
  }, []);

  const wrap = useCallback(async (username: string, year?: number, email?: string | null) => {
    inflight.current?.abort();
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setScreen({ name: "loading", username, year: year ?? defaultYear() });
    void loadPlayer(); // fetch the player code while the API works
    try {
      const stats = await fetchWrapped(username, year, ctrl.signal);
      if (email) startSubscribe(username, email); // only once we know the username is real
      setScreen(stats.slides ? { name: "result", stats } : { name: "empty", stats });
    } catch (e) {
      if (ctrl.signal.aborted) return;
      window.history.replaceState(null, "", window.location.pathname); // a refresh shouldn't repeat the failure
      const error = e instanceof ApiError ? e.message : "Something went wrong. Try again.";
      setScreen({ name: "landing", username, email, error });
    }
  }, [startSubscribe]);

  const goHome = useCallback(() => {
    inflight.current?.abort();
    writeUrl();
    setScreen((s) => ({ name: "landing", username: "username" in s ? s.username : undefined }));
  }, []);

  // Open ?u= on first load, and follow the back/forward buttons.
  useEffect(() => {
    const open = () => {
      const { username, year } = readUrl();
      if (username) void wrap(username, year);
      else {
        inflight.current?.abort();
        setScreen({ name: "landing" });
      }
    };
    open();
    window.addEventListener("popstate", open);
    return () => window.removeEventListener("popstate", open);
  }, [wrap]);

  // Braces matter: newer browsers return a Promise from scrollTo, and an effect
  // that returns anything but a function makes React crash on the next change.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [screen.name]);

  switch (screen.name) {
    case "landing":
      return (
        <Landing
          key={screen.error ?? "landing"}
          year={defaultYear()}
          initialUsername={screen.username}
          initialEmail={screen.email ?? undefined}
          error={screen.error}
          onSubmit={({ username, email }: LandingSubmit) => {
            setSub({ kind: "idle" });
            setAskedToSubscribe(!!email);
            writeUrl(username);
            void wrap(username, undefined, email);
          }}
        />
      );
    case "loading":
      return <Loading username={screen.username} year={screen.year} onCancel={goHome} />;
    case "empty": {
      const { username, year } = screen.stats.player;
      return (
        <Empty
          username={username}
          year={year}
          canTryLastYear={year === defaultYear()}
          subscribe={sub}
          onLastYear={() => {
            writeUrl(username, year - 1);
            void wrap(username, year - 1);
          }}
          onHome={goHome}
        />
      );
    }
    case "result":
      return (
        <Result
          stats={screen.stats}
          subscribe={sub}
          askedToSubscribe={askedToSubscribe}
          onSubscribe={(email) => startSubscribe(screen.stats.player.username, email)}
          onHome={goHome}
        />
      );
  }
}
