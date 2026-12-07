import { useState } from "react";
import { checkEmail } from "../rules";

export type SubscribeState =
  | { kind: "idle" }
  | { kind: "sending"; email: string }
  | { kind: "sent"; email: string }
  | { kind: "error"; email: string; message: string };

/** What happened to the weekly-email sign-up (ticked on the landing page, or the card below). */
export function SubscribeStatus({ state }: { state: SubscribeState }) {
  if (state.kind === "idle") return null;
  return (
    <p className={`notice ${state.kind}`} role="status">
      {state.kind === "sending" && "Signing you up for the weekly review…"}
      {state.kind === "sent" && (
        <>Check <b>{state.email}</b> for a link to confirm your weekly review.</>
      )}
      {state.kind === "error" && state.message}
    </p>
  );
}

/** Offer the weekly review after the Wrapped, unless they already asked for it. */
export function SubscribeCard({ state, onSubscribe }: { state: SubscribeState; onSubscribe: (email: string) => void }) {
  const [email, setEmail] = useState(state.kind === "error" ? state.email : "");
  const [problem, setProblem] = useState<string | null>(null);

  if (state.kind === "sending" || state.kind === "sent") return <SubscribeStatus state={state} />;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const bad = checkEmail(email);
    setProblem(bad);
    if (!bad) onSubscribe(email.trim());
  };

  return (
    <form className="card subscribe" onSubmit={submit} noValidate>
      <h2 className="card-title">Get a weekly review</h2>
      <p className="fine">Every Saturday morning: your games, results and rating moves from the week.</p>
      <label htmlFor="sub-email" className="sr-only">Email address</label>
      <div className="inline">
        <input
          id="sub-email"
          className="input"
          type="email"
          autoComplete="email"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-invalid={!!problem}
        />
        <button className="btn secondary" type="submit">Subscribe</button>
      </div>
      {(problem || state.kind === "error") && (
        <p className="problem" role="alert">{problem ?? (state.kind === "error" ? state.message : "")}</p>
      )}
    </form>
  );
}
