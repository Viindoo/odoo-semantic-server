// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment happy-dom
/**
 * A stored time is shown in the viewer's zone, whatever zone the server is in.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { formatTimestamp, formatUtc, localizeTimes, parseInstant } from '../time';

const zone = process.env.TZ;
beforeEach(() => { process.env.TZ = 'Asia/Ho_Chi_Minh'; }); // UTC+7, no DST
afterEach(() => {
  if (zone === undefined) delete process.env.TZ;
  else process.env.TZ = zone;
});

describe('formatTimestamp', () => {
  it('shows a UTC instant in the viewer zone, across midnight', () => {
    expect(formatTimestamp('2026-12-24T20:05:09.123456+00:00')).toBe('2026-12-25 03:05');
  });

  it('gives the same text for one instant whatever offset it was sent with', () => {
    expect(formatTimestamp('2026-12-24T15:05:09-05:00')).toBe('2026-12-25 03:05');
  });

  it('cuts to the day or the second of the viewer zone', () => {
    expect(formatTimestamp('2026-12-24T20:05:09+00:00', 'day')).toBe('2026-12-25');
    expect(formatTimestamp('2026-12-24T20:05:09+00:00', 'second')).toBe('2026-12-25 03:05:09');
  });

  it('shows a dash for a missing or unreadable time', () => {
    expect([null, undefined, '', 'soon'].map((v) => formatTimestamp(v))).toEqual(['-', '-', '-', '-']);
  });
});

it('reads the "date time" form of Python str() as the same instant', () => {
  expect(parseInstant('2026-12-24 20:05:09+00:00')).toBe(Date.UTC(2026, 11, 24, 20, 5, 9));
});

describe('LocalTime markup', () => {
  it('is labelled UTC until the script puts the local time in place', () => {
    const iso = '2026-12-24T20:05:09+00:00';
    document.body.innerHTML =
      `<p>Created <time datetime="${iso}" data-local-time="minute">${formatUtc(iso)}</time></p>`;
    expect(document.body.textContent).toBe('Created 2026-12-24 20:05 UTC');
    localizeTimes(document);
    expect(document.body.textContent).toBe('Created 2026-12-25 03:05');
  });
});
