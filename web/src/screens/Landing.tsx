import { useEffect, useRef, useState } from "react";
import { Board } from "../components/Board";
import { Credit } from "../components/Credit";
import { Header } from "../components/Header";
import { checkEmail, checkUsername } from "../rules";

export type LandingSubmit = { username: string; email: string | null };

type Props = {
  year: number;
  initialUsername?: string;
  initialEmail?: string;
  error?: string | null;
  onSubmit: (s: LandingSubmit) => void;
};

// design/canvas/Main.dc.html
export function Landing({ year, initialUsername = "", initialEmail, error, onSubmit }: Props) {
  const [username, setUsername] = useState(initialUsername);
  const [weekly, setWeekly] = useState(!!initialEmail);
  const [email, setEmail] = useState(initialEmail ?? "");
  const [problem, setProblem] = useState<{ field: "username" | "email"; text: string } | null>(
    error ? { field: "username", text: error } : null,
  );
  const usernameRef = useRef<HTMLInputElement>(null);
  const emailRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (error) usernameRef.current?.focus();
  }, [error]);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const badName = checkUsername(username);
    if (badName) {
      setProblem({ field: "username", text: badName });
      usernameRef.current?.focus();
      return;
    }
    const badEmail = weekly ? checkEmail(email) : null;
    if (badEmail) {
      setProblem({ field: "email", text: badEmail });
      emailRef.current?.focus();
      return;
    }
    setProblem(null);
    onSubmit({ username: username.trim().toLowerCase(), email: weekly ? email.trim() : null });
  };

  return (
    <main className="screen">
      <Header right="Unofficial · for Chess.com players" />
      <form className="landing" onSubmit={submit} noValidate>
        <Board />
        <h1 className="hero">Your {year} in chess, wrapped.</h1>
        <p className="lede">Every game you played in {year}, turned into a 30-second story about your year.</p>

        <div className="field">
          <label htmlFor="username">Chess.com username</label>
          <input
            id="username"
            ref={usernameRef}
            className="input"
            type="text"
            inputMode="text"
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            placeholder="e.g. rhythmbear1"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            aria-invalid={problem?.field === "username"}
            aria-describedby={problem?.field === "username" ? "form-problem" : undefined}
          />
          {problem?.field === "username" && (
            <p id="form-problem" className="problem" role="alert">{problem.text}</p>
          )}
          <button className="btn primary" type="submit">Wrap my year</button>
        </div>

        <div className="landing-foot">
          <label className="check">
            <input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} />
            Also email me a weekly review of my games
          </label>
          {weekly && (
            <div className="field">
              <label htmlFor="email" className="sr-only">Email address</label>
              <input
                id="email"
                ref={emailRef}
                className="input"
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-invalid={problem?.field === "email"}
                aria-describedby={problem?.field === "email" ? "form-problem" : "email-note"}
              />
              {problem?.field === "email" ? (
                <p id="form-problem" className="problem" role="alert">{problem.text}</p>
              ) : (
                <p id="email-note" className="fine">Every Saturday morning. We'll email a link to confirm first.</p>
              )}
            </div>
          )}
          <p className="fine">Uses public game data only. No Chess.com login needed.</p>
          <Credit />
        </div>
      </form>
    </main>
  );
}
