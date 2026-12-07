import { useEffect, useState } from "react";
import { Board } from "../components/Board";
import { Header } from "../components/Header";

// The API answers in 1-15 s (cache hit to the heaviest account, measured in C2).
const STEPS = [
  "Fetching your games from Chess.com",
  "Reading every move",
  "Naming your openings",
  "Hunting for your biggest upset",
  "Counting the late nights",
  "Picking your persona",
];

export function Loading({ username, year, onCancel }: { username: string; year: number; onCancel: () => void }) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const id = window.setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 2400);
    return () => window.clearInterval(id);
  }, []);

  return (
    <main className="screen">
      <Header />
      <div className="loading">
        <Board size={168} touring />
        <h1 className="title">Wrapping @{username}'s {year}…</h1>
        <p className="lede" aria-live="polite">{STEPS[step]}</p>
        <p className="fine">A busy year takes up to 15 seconds.</p>
      </div>
      <div className="foot">
        <button type="button" className="btn ghost" onClick={onCancel}>Try a different username</button>
      </div>
    </main>
  );
}
