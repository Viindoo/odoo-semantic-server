// SPDX-License-Identifier: AGPL-3.0-or-later
// Hooks that keep the Profiles & Repositories page current without reloads.
import { useCallback, useEffect, useRef, useState } from 'react';
import { submitJson } from '../../lib/apiClient';
import { isJobLive, lastLogLine } from '../../lib/jobs';

export const POLL_MS = 4000;

/**
 * Run `poll` every POLL_MS while `active`; never two at once. A hidden tab
 * pauses it, and showing the tab again runs it at once.
 */
export function usePolling(active: boolean, poll: () => Promise<unknown>): void {
  const latest = useRef(poll);
  latest.current = poll;
  useEffect(() => {
    if (!active) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let running = false;
    let stopped = false;
    const schedule = () => {
      clearTimeout(timer);
      if (!stopped && !document.hidden) timer = setTimeout(tick, POLL_MS);
    };
    const tick = async () => {
      if (running || stopped || document.hidden) return;
      running = true;
      await latest.current();
      running = false;
      schedule();
    };
    const onVisibility = () => {
      clearTimeout(timer);
      void tick();
    };
    schedule();
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [active]);
}

export interface JobView {
  id: number;
  status: string;
  /** What the job is doing now: the last line of its log. */
  step: string | null;
  error: string | null;
}

/** The state of one index job, followed until it ends; `onEnd` runs then. */
export function useJob(jobId: number | null, onEnd: () => void): JobView | null {
  const [job, setJob] = useState<JobView | null>(null);
  const ended = useRef(onEnd);
  ended.current = onEnd;
  const followed = useRef(jobId);
  followed.current = jobId;

  const read = useCallback(async () => {
    if (jobId === null) return;
    const r = await submitJson<{
      status?: string; error_msg?: string | null; log?: { tail?: string | null } | null;
    }>(`/api/jobs/${jobId}/status`, { method: 'GET', stepUp: false });
    if (!r.ok || !r.data.status || followed.current !== jobId) return;
    const status = r.data.status;
    setJob({ id: jobId, status, step: lastLogLine(r.data.log?.tail), error: r.data.error_msg ?? null });
    if (!isJobLive(status)) ended.current();
  }, [jobId]);

  const current = job?.id === jobId ? job : null;
  useEffect(() => {
    if (jobId !== null) void read();
  }, [jobId, read]);
  usePolling(jobId !== null && (current === null || isJobLive(current.status)), read);
  return current;
}

/** Which requests are in flight, by name, so their buttons can be disabled. */
export function useInFlight(): {
  busy: (name: string) => boolean;
  run: <T>(name: string, request: () => Promise<T>) => Promise<T>;
} {
  const [names, setNames] = useState<ReadonlySet<string>>(new Set());
  const run = useCallback(async <T,>(name: string, request: () => Promise<T>): Promise<T> => {
    setNames((s) => new Set(s).add(name));
    try {
      return await request();
    } finally {
      setNames((s) => {
        const rest = new Set(s);
        rest.delete(name);
        return rest;
      });
    }
  }, []);
  return { busy: (name) => names.has(name), run };
}
