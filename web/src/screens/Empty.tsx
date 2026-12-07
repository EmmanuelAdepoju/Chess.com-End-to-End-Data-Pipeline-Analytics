import { Credit } from "../components/Credit";
import { Header } from "../components/Header";
import { SubscribeStatus, type SubscribeState } from "../components/Subscribe";

type Props = {
  username: string;
  year: number;
  canTryLastYear: boolean;
  subscribe: SubscribeState;
  onLastYear: () => void;
  onHome: () => void;
};

// design/canvas/Empty-NoGames.dc.html: payload.slides is null.
export function Empty({ username, year, canTryLastYear, subscribe, onLastYear, onHome }: Props) {
  return (
    <main className="screen">
      <Header onHome={onHome} />
      <div className="empty">
        <div className="empty-icon" aria-hidden="true">♚</div>
        <h1 className="title">No games in {year}{canTryLastYear ? " yet" : ""}.</h1>
        <p className="lede">
          We found @{username}, but there are no finished games in {year} to wrap.
          {canTryLastYear ? " Play a few and come back." : ""}
        </p>
        <div className="stack">
          <button type="button" className="btn primary" onClick={onHome}>Try another username</button>
          {canTryLastYear && (
            <button type="button" className="btn outline" onClick={onLastYear}>
              See my {year - 1} Wrapped instead
            </button>
          )}
        </div>
        <SubscribeStatus state={subscribe} />
      </div>
      <Credit />
    </main>
  );
}
