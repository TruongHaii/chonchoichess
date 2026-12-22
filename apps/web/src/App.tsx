import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useParams } from 'react-router';
import { ApiError } from './api/client';
import { SettingsProvider } from './i18n';
import { Dashboard } from './pages/Dashboard';
import { Entry } from './pages/Entry';
import { Workspace } from './pages/Workspace';
import { Resources } from '@/pages/Resources';
import { Practice } from './pages/Practice';
import { Privacy } from './pages/Privacy';
import { Download } from './pages/Download';
import { registerWorker } from './lib/install';
import { usePublic } from './lib/site';
import { useEffect } from 'react';

export const queryClient = () => new QueryClient({
  defaultOptions: {
    queries: { staleTime: 60_000, refetchOnWindowFocus: false, retry: (count, error) => count < 1 && error instanceof ApiError && error.code === 'NETWORK', retryDelay: 400 },
  },
});

/** A new key per player: nothing of the previous one can stay on the screen. */
function Player() {
  const { username = '' } = useParams();
  const name = username.toLowerCase();
  return <Workspace key={name} username={name} />;
}

export function Screens() {
  const publicSite = usePublic();
  useEffect(() => { if (publicSite) registerWorker(); }, [publicSite]);  // the public site can be installed on a phone
  return (
    <Routes>
      <Route path="/" element={<Entry />} />
      <Route path="/players/:username" element={<Player />} />
      <Route path="/players/:username/dashboard" element={<Dashboard />} />
      <Route path="/players/:username/practice" element={<Practice />} />
      <Route path="/resources" element={<Resources />} />
      <Route path="/privacy" element={<Privacy />} />
      <Route path="/download" element={<Download />} />
      <Route path="/study" element={<Workspace key="study" username={null} />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function App() {
  const [client] = useState(queryClient);
  return (
    <QueryClientProvider client={client}>
      <SettingsProvider>
        {/* Without transitions each key press is on the screen before the next one is handled. */}
        <BrowserRouter useTransitions={false}><Screens /></BrowserRouter>
      </SettingsProvider>
    </QueryClientProvider>
  );
}
