// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The one way the pages show a stored time. The API sends instants with their
 * UTC offset; only the browser knows the viewer's zone, so the text is made
 * there: `<Time>` in React islands, `<LocalTime>` in Astro markup.
 */

export type TimePrecision = 'day' | 'minute' | 'second';

/** Milliseconds since the epoch; NaN when unknown. */
export function parseInstant(iso: string | null | undefined): number {
  // Python's str() puts a space where ISO 8601 has a "T".
  return iso ? new Date(iso.replace(' ', 'T')).getTime() : NaN;
}

const pad = (n: number) => String(n).padStart(2, '0');

/** "YYYY-MM-DD[ HH:mm[:ss]]" in the viewer's time zone, or "-" when unknown. */
export function formatTimestamp(
  iso: string | null | undefined, precision: TimePrecision = 'minute',
): string {
  const ms = parseInstant(iso);
  if (Number.isNaN(ms)) return '-';
  const d = new Date(ms);
  const day = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  if (precision === 'day') return day;
  const minute = `${day} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return precision === 'second' ? `${minute}:${pad(d.getSeconds())}` : minute;
}

/** The same shape in UTC, labelled: what a page says before its script runs. */
export function formatUtc(iso: string, precision: TimePrecision = 'minute'): string {
  const ms = parseInstant(iso);
  if (Number.isNaN(ms)) return '-';
  const length = { day: 10, minute: 16, second: 19 }[precision];
  return `${new Date(ms).toISOString().slice(0, length).replace('T', ' ')} UTC`;
}

/** Fill every `<LocalTime>` under `root` with the viewer's local time. */
export function localizeTimes(root: ParentNode): void {
  for (const node of root.querySelectorAll<HTMLTimeElement>('time[data-local-time]')) {
    node.textContent = formatTimestamp(node.dateTime, node.dataset.localTime as TimePrecision);
  }
}
