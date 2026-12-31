import { useEffect, useState } from 'react';
import { stats } from './api';
import Downloads from './components/Downloads';
import Library from './components/Library';
import { bytes } from './format';
import { LiveContext, useLiveUpdates, useStats } from './hooks';

const currentView = () => (location.hash === '#biblioteca' ? 'library' : 'downloads');

function Header({ view, live }: { view: string; live: boolean }) {
  const { data } = useStats();
  return (
    <header className="top">
      <a className="brand" href="#downloads">
        <img src="/favicon.svg" alt="" width="34" height="34" />
        youtube-downloader
      </a>
      <nav aria-label="Principal">
        <a href="#downloads" aria-current={view === 'downloads' ? 'page' : undefined}>Downloads</a>
        <a href="#biblioteca" aria-current={view === 'library' ? 'page' : undefined}>
          Biblioteca {data && <span className="count">{data.counts.done}</span>}
        </a>
      </nav>
      <div className="system">
        {data && <span>{bytes(data.bytes)} guardados</span>}
        {data && <span>{data.limits.session_remaining} downloads restantes nas próximas 24 horas</span>}
        <span className={live ? 'link on' : 'link'}>{live ? 'Ao vivo' : 'Reconectando'}</span>
      </div>
    </header>
  );
}

function ReadyApp() {
  const live = useLiveUpdates();
  const [view, setView] = useState(currentView);
  useEffect(() => {
    const change = () => setView(currentView());
    addEventListener('hashchange', change);
    return () => removeEventListener('hashchange', change);
  }, []);
  return (
    <LiveContext.Provider value={live}>
      <Header view={view} live={live} />
      <main>{view === 'library' ? <Library /> : <Downloads />}</main>
    </LiveContext.Provider>
  );
}

export default function App() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    stats().catch(() => undefined).finally(() => setReady(true));
  }, []);
  if (!ready) return null;
  return <ReadyApp />;
}
