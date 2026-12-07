import { Credit, PROFILE_URL } from "../components/Credit";
import { Header } from "../components/Header";

// /privacy. Keep this in step with what the code does: api/app/subscriptions.py
// (what a subscriber's record holds, unsubscribe, delete), the 30-day TTLs on
// wrapped_cache and renders, the wrapped bucket's lifecycle rule
// (infra/main.tf), and the log lines in api/app (usernames, hashed IPs).
const UPDATED = "7 December 2026";

export function Privacy() {
  return (
    <main className="screen privacy">
      <Header onHome={() => (window.location.href = "/")} />
      <article className="prose">
        <p className="eyebrow">Privacy</p>
        <h1 className="title">What we keep, and for how long</h1>
        <p className="lede">
          The short version: Chess Wrapped reads public Chess.com game data, keeps as little as it can,
          and deletes it on a timer. No accounts, no cookies, no ads, no analytics.
        </p>

        <h2>If you just look at a Wrapped</h2>
        <ul>
          <li>You give us a Chess.com username. Your browser also sends its timezone, so the times in your Wrapped are your local times.</li>
          <li>We fetch that player's games from Chess.com's public API. We never ask for a Chess.com login.</li>
          <li>We keep the finished Wrapped (the numbers on the slides, not the games) for <b>30 days</b>, so coming back is instant. Then it's deleted automatically.</li>
          <li>If you make the video, the MP4 is kept for <b>30 days</b>, then deleted. Its download link stops working after an hour.</li>
        </ul>

        <h2>If you sign up for the weekly review</h2>
        <ul>
          <li>We keep your email address, Chess.com username, timezone, and when you signed up.</li>
          <li>Nothing is sent until you click the link in the confirmation email. That link expires after 48 hours.</li>
          <li>Once you confirm, we store your games from 1 January this year (from last January if you join between January and March), so each week's review can compare against your history.</li>
          <li>
            Every email has two links. <b>Unsubscribe</b> stops the emails. <b>Delete my data</b> removes
            your address, settings and stored games straight away.
          </li>
        </ul>

        <h2>Who else handles the data</h2>
        <ul>
          <li><b>Google Cloud and Firebase</b> host the site, run the code and store the data, in the United States.</li>
          <li><b>Resend</b> sends the emails, so it sees your address and what we send you.</li>
          <li><b>Chess.com</b> gets our requests for public game data by username. Those requests come from our servers, so Chess.com doesn't get your email or IP address from us.</li>
        </ul>
        <p>Nobody else. Nothing is sold or shared for advertising.</p>

        <h2>Logs and abuse protection</h2>
        <ul>
          <li>To stop abuse, the server counts requests per IP address. The counts live only in the server's memory: they're never saved, and they're gone when it restarts.</li>
          <li>Our logs record usernames and a scrambled (hashed) form of IP addresses. Google's request logs, which include IP addresses, are kept for 30 days.</li>
        </ul>

        <h2>Cookies and tracking</h2>
        <p>The site sets no cookies and runs no analytics or tracking scripts. Fonts are served from this site, not from a font service.</p>

        <h2>Questions or deletion requests</h2>
        <p>
          Chess Wrapped is a personal project by Emmanuel Adepoju. For anything not covered by the links in the
          emails, {PROFILE_URL ? <a href={PROFILE_URL} target="_blank" rel="noopener noreferrer">message him on LinkedIn</a> : "contact him"}.
        </p>
        <p className="fine">Last updated {UPDATED}. Chess Wrapped is not affiliated with Chess.com.</p>
      </article>
      <Credit />
    </main>
  );
}
