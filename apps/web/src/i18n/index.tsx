import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { ApiError } from '@/api/client';
import { en, type Key, vi } from './messages';

export type { Key };
type Theme = 'light' | 'dark';
type Values = Record<string, string | number>;

/** Storage can be switched off in a browser. Preferences then last until the page closes. */
export function stored<T>(key: string, fallback: T): T {
  try {
    const text = localStorage.getItem('cpl.' + key);
    return text === null ? fallback : (JSON.parse(text) as T);
  } catch {
    return fallback;
  }
}

export function store(key: string, value: unknown) {
  try {
    localStorage.setItem('cpl.' + key, JSON.stringify(value));
  } catch {
    /* nothing to do: the preference only lasts for this visit */
  }
}

export function useStored<T>(key: string, fallback: T) {
  const [value, set] = useState<T>(() => stored(key, fallback));
  const change = useCallback((next: T) => { set(next); store(key, next); }, [key]);
  return [value, change] as const;
}

interface Settings {
  lang: 'vi' | 'en';
  theme: Theme;
  t: (key: Key, values?: Values) => string;
  explain: (error: unknown) => string;
  toggleLang: () => void;
  toggleTheme: () => void;
}

const Context = createContext<Settings | null>(null);

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useStored<'vi' | 'en'>('lang', 'vi');
  const [theme, setTheme] = useStored<Theme>('theme', matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  const value = useMemo<Settings>(() => {
    const words = lang === 'vi' ? vi : en;
    const t = (key: Key, values: Values = {}) => (words[key] ?? '').replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ''));
    return {
      lang, theme, t,
      explain: (error) => {
        const code = error instanceof ApiError ? error.code : 'CLIENT';
        const key = `error.${code}` as Key;
        return key in words ? t(key, { seconds: error instanceof ApiError ? Number(error.details.retryAfter ?? 60) : 60, site: error instanceof ApiError ? String(error.details.site ?? 'Chess.com') : 'Chess.com' }) : t('error.unknown', { code });
      },
      toggleLang: () => setLang(lang === 'vi' ? 'en' : 'vi'),
      toggleTheme: () => setTheme(theme === 'dark' ? 'light' : 'dark'),
    };
  }, [lang, theme, setLang, setTheme]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useSettings(): Settings {
  const value = useContext(Context);
  if (!value) throw new Error('SettingsProvider is missing');
  return value;
}
