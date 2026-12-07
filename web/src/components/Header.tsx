export function Header({ right, onHome }: { right?: React.ReactNode; onHome?: () => void }) {
  return (
    <header className="topbar">
      {onHome ? (
        <button type="button" className="wordmark link" onClick={onHome}>Chess Wrapped</button>
      ) : (
        <span className="wordmark">Chess Wrapped</span>
      )}
      {right && <span className="topbar-right">{right}</span>}
    </header>
  );
}
