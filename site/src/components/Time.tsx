// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useState } from 'react';
import { formatTimestamp, type TimePrecision } from '../lib/time';

/**
 * A stored time in the viewer's time zone, for React islands. The server does
 * not know that zone, so the text appears once the page runs in the browser.
 * `short` leaves out the current year.
 */
export default function Time({ iso, precision = 'minute', short = false }: {
  iso: string | null | undefined; precision?: TimePrecision; short?: boolean;
}) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const text = mounted ? formatTimestamp(iso, precision) : '';
  const thisYear = short && text.startsWith(`${new Date().getFullYear()}-`);
  return <span className="whitespace-nowrap" title={text}>{thisYear ? text.slice(5) : text}</span>;
}
