import { type ReactNode, useLayoutEffect, useRef } from 'react';
import { useSettings } from '@/i18n';

export const SITE = 'Chốn Chơi Chess';

const PATHS = {
  menu: 'M3 5h14M3 10h14M3 15h14', first: 'M5 4v12M15 4l-7 6 7 6', previous: 'M13 4l-7 6 7 6', next: 'M7 4l7 6-7 6', last: 'M15 4v12M5 4l7 6-7 6',
  play: 'M6 4l10 6-10 6z', pause: 'M7 4v12M13 4v12', flip: 'M6.5 16V4M3 7.5L6.5 4 10 7.5M13.5 4v12M10 12.5l3.5 3.5 3.5-3.5', copy: 'M7 7h9v9H7zM4 13V4h9',
  close: 'M5 5l10 10M15 5L5 15', calendar: 'M4 5h12v11H4zM4 8.5h12M7 3v3.5M13 3v3.5', filter: 'M3 5h14M6 10h8M8.5 15h3', sun: 'M10 6.5a3.5 3.5 0 100 7 3.5 3.5 0 000-7zM10 2v1.5M10 16.5V18M2 10h1.5M16.5 10H18M4.3 4.3l1 1M14.7 14.7l1 1M4.3 15.7l1-1M14.7 5.3l1-1',
  moon: 'M16 12.5A6.5 6.5 0 017.5 4 6.5 6.5 0 1016 12.5z', refresh: 'M16 10a6 6 0 11-2-4.5M16 3v4h-4', out: 'M8 4H4v12h12v-4M11 4h5v5M16 4l-8 8', star: 'M10 3l2.1 4.5 4.9.6-3.6 3.3 1 4.9L10 13.9l-4.4 2.4 1-4.9L3 8.1l4.9-.6z',
} as const;

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return <svg className="icon" viewBox="0 0 20 20" aria-hidden="true"><path d={PATHS[name]} /></svg>;
}

export function IconButton({ icon, label, onClick, disabled, pressed, className = '' }: { icon: keyof typeof PATHS; label: string; onClick: () => void; disabled?: boolean; pressed?: boolean; className?: string }) {
  return <button type="button" className={`icon-button ${className}`} aria-label={label} title={label} onClick={onClick} disabled={disabled} aria-pressed={pressed}><Icon name={icon} /></button>;
}

export function Notice({ tone = 'info', children, action }: { tone?: 'info' | 'error'; children: ReactNode; action?: ReactNode }) {
  return <div className={`notice ${tone}`} role={tone === 'error' ? 'alert' : 'status'}><div>{children}</div>{action}</div>;
}

export function Failure({ error, retry }: { error: unknown; retry?: () => void }) {
  const { t, explain } = useSettings();
  return <Notice tone="error" action={retry && <button type="button" className="button small" onClick={retry}>{t('app.retry')}</button>}>{explain(error)}</Notice>;
}

/** The native dialog keeps the focus inside, closes on Escape and gives the focus back. */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { t } = useSettings();
  const box = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {  // it has to close while it is still in the page, or the focus is lost
    const dialog = box.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog ref={box} className="dialog" aria-label={title} onCancel={(event) => { event.preventDefault(); onClose(); }} onClick={(event) => event.target === box.current && onClose()}>
      <div className="dialog-body">
        <header><h2>{title}</h2><IconButton icon="close" label={t('app.close')} onClick={onClose} /></header>
        {children}
      </div>
    </dialog>
  );
}

export function Preferences() {
  const { t, lang, theme, toggleLang, toggleTheme } = useSettings();
  return (
    <>
      <button type="button" className="button quiet" onClick={toggleLang} aria-label={t('app.language')} title={t('app.language')}>{lang === 'vi' ? 'VI' : 'EN'}</button>
      <IconButton icon={theme === 'dark' ? 'sun' : 'moon'} label={t('app.theme')} onClick={toggleTheme} />
    </>
  );
}
