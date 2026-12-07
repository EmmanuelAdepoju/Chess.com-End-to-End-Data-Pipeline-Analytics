import { Suspense, lazy } from "react";
import type { WrappedStats } from "../../../pipeline/contracts/wrapped-stats";
import { Credit } from "../components/Credit";
import { Header } from "../components/Header";
import { VideoActions } from "../components/VideoActions";
import { SubscribeCard, SubscribeStatus, type SubscribeState } from "../components/Subscribe";

export const loadPlayer = () => import("../WrappedPlayer");
const WrappedPlayer = lazy(loadPlayer);

type Props = {
  stats: WrappedStats;
  subscribe: SubscribeState;
  askedToSubscribe: boolean;
  onSubscribe: (email: string) => void;
  onHome: () => void;
};

export function Result({ stats, subscribe, askedToSubscribe, onSubscribe, onHome }: Props) {
  const { username, year } = stats.player;
  const intro = stats.slides!.intro;
  const persona = stats.slides!.persona;

  return (
    <main className="screen result">
      <Header onHome={onHome} right={`@${username} · ${year}`} />
      <div className="result-body">
        <div className="player-frame">
          <Suspense fallback={<div className="player-loading" />}>
            <WrappedPlayer stats={stats} />
          </Suspense>
        </div>
        <aside className="result-side">
          <p className="eyebrow">Your {year}, wrapped</p>
          <h1 className="title">
            {intro.games_played.toLocaleString()} games{persona ? `. ${persona.title}.` : "."}
          </h1>
          <p className="fine">Tap the video to pause. Use the bar to skip around.</p>
          <VideoActions key={`${username}-${year}`} username={username} year={year} />
          {askedToSubscribe ? <SubscribeStatus state={subscribe} /> : <SubscribeCard state={subscribe} onSubscribe={onSubscribe} />}
          <button type="button" className="btn outline" onClick={onHome}>Wrap another username</button>
          <Credit />
        </aside>
      </div>
    </main>
  );
}
