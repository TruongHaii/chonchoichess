/** Calendar days are plain text such as 2026-12-31. Only the server turns them into moments. */
export const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

const usable = (zone: string) => {
  try {
    return !!new Intl.DateTimeFormat('en', { timeZone: zone });
  } catch {
    return false;
  }
};

/** The stored choice, or the zone of the browser when there is none or it is not known here. */
export const zoneOf = (choice: string) => (choice && usable(choice) ? choice : browserZone());

export const zones = (): string[] => {
  const first = ['Asia/Ho_Chi_Minh', 'Australia/Melbourne', 'UTC'];
  return [...first, ...Intl.supportedValuesOf('timeZone').filter((zone) => !first.includes(zone) && zone !== 'Asia/Saigon')];
};

export function dayIn(zone: string, moment: string | number | Date = Date.now()): string {
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit', calendar: 'gregory', numberingSystem: 'latn' }).formatToParts(new Date(moment));
  const part = (type: string) => parts.find((one) => one.type === type)!.value;
  return `${part('year').padStart(4, '0')}-${part('month')}-${part('day')}`;
}

const split = (day: string) => day.split('-').map(Number) as [number, number, number];
const utc = (day: string) => { const [year, month, date] = split(day); return new Date(Date.UTC(year, month - 1, date)); };

export const addDays = (day: string, days: number) => { const date = utc(day); date.setUTCDate(date.getUTCDate() + days); return date.toISOString().slice(0, 10); };
export const addMonths = (month: string, months: number) => { const [year, number] = split(month + '-01'); return new Date(Date.UTC(year, number - 1 + months, 1)).toISOString().slice(0, 7); };
/** 0 is Monday. */
export const weekday = (day: string) => (utc(day).getUTCDay() + 6) % 7;
/** Half-typed years and days that do not exist are no day. */
export const isDay = (day: string | null): day is string => !!day && /^(19[7-9]\d|2\d{3})-\d\d-\d\d$/.test(day) && !Number.isNaN(utc(day).getTime()) && utc(day).toISOString().slice(0, 10) === day;

export const showDay = (day: string, lang: string, options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'numeric', year: 'numeric' }) => utc(day).toLocaleDateString(lang, { ...options, timeZone: 'UTC' });
