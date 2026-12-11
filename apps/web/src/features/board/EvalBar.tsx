import type { Color, Evaluation } from '@/api/client';
import { useSettings } from '@/i18n';
import { showEval, tilt } from '@/lib/chess';

/** White's share always starts at White's side of the board. Flipping turns the bar, never the sign. */
export function EvalBar({ value, bottom }: { value: Evaluation | null; bottom: Color }) {
  const { t } = useSettings();
  const height = tilt(value);
  const text = showEval(value);
  return (
    <div className={`eval-bar ${bottom} ${height === null ? 'unknown' : ''}`} role="img" title={t('bar.legend')} aria-label={height === null ? t('bar.none') : t('bar.label', { value: text })}>
      <div className="eval-white" style={{ height: `${height === null ? 50 : (height + 1) * 50}%` }} />
      <span className="number">{showEval(value, 1)}</span>
    </div>
  );
}
