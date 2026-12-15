import { useSyncExternalStore } from 'react';

/** Chrome's offer to install the site as an app, kept until the page shows its own button. */
type Offer = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };

let offer: Offer | null = null;
const watchers = new Set<() => void>();
const changed = () => watchers.forEach((watch) => watch());

if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (event) => { event.preventDefault(); offer = event as Offer; changed(); });
  window.addEventListener('appinstalled', () => { offer = null; changed(); });
}

export function useInstall(): { ready: boolean; install: () => Promise<void> } {
  const ready = useSyncExternalStore((watch) => { watchers.add(watch); return () => watchers.delete(watch); }, () => offer !== null);
  return {
    ready,
    install: async () => {
      const shown = offer;
      offer = null;  // Chrome lets an offer be used once
      changed();
      if (shown) { await shown.prompt(); await shown.userChoice; }
    },
  };
}

/** True when the site was opened from its icon on the home screen. */
export const installed = () => typeof window !== 'undefined' && (window.matchMedia?.('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true);

/** The service worker that makes the public site installable. Only in a built site, so it never stands in the way of development. */
export function registerWorker() {
  if (import.meta.env.PROD && 'serviceWorker' in navigator) void navigator.serviceWorker.register('/sw.js').catch(() => undefined);
}
