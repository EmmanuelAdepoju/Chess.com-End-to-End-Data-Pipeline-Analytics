// "Built by" line on every screen. Set the profile link here.
const AUTHOR = "Emmanuel Adepoju";
export const PROFILE_URL: string | null = "https://www.linkedin.com/in/adepojuemmanuel/"; // LinkedIn

export function Credit() {
  return (
    <p className="credit">
      Built by{" "}
      {PROFILE_URL ? (
        <a href={PROFILE_URL} target="_blank" rel="noopener noreferrer">{AUTHOR}</a>
      ) : (
        AUTHOR
      )}
      <span aria-hidden="true"> · </span>
      <a href="/privacy">Privacy</a>
      <span aria-hidden="true"> · </span>
      Not affiliated with Chess.com
    </p>
  );
}
