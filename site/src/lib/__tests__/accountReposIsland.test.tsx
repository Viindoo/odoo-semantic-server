// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The index badge of "My Repositories": the member who started an index run is
 * told how it stands, whatever status the job has, and never that it is still
 * indexing once it has ended.
 */
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { JOB_STATUSES, isJobLive } from '../jobs';

const submitJson = vi.hoisted(() => vi.fn());
vi.mock('../apiClient', () => ({ submitJson }));

import ReposIsland from '../../pages/account/_repos-island';

const PROFILES = [{
  id: 1, name: 'shop_17', odoo_version: '17.0', tenant_id: 5,
  repos: [{ id: 9, url: 'https://github.com/o/r', branch: '17.0', clone_status: 'cloned', tenant_id: 5 }],
}];

let root: Root;
let page: HTMLElement;

beforeEach(async () => {
  vi.useFakeTimers();
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  page = document.body.appendChild(document.createElement('div'));
  root = createRoot(page);
  await act(async () => root.render(
    <ReposIsland
      initialProfiles={PROFILES}
      initialTenants={[{ tenant_id: 5, name: 'Shop', role: 'member' }]}
      isAdmin={false}
    />,
  ));
});

afterEach(async () => {
  await act(async () => root.unmount());
  page.remove();
  vi.useRealTimers();
  submitJson.mockReset();
});

const byId = (id: string) => page.querySelector<HTMLElement>(`[data-testid="${id}"]`)!;

/** Index the profile; the job answers *status* from the first poll on. */
async function shownFor(status: string) {
  submitJson.mockImplementation(async (url: string) => ({
    ok: true, status: 200,
    data: url.endsWith('/index') ? { job_id: 3, message: 'Job #3 started.' } : { status },
  }));
  await act(async () => byId('index-repo-button-9').click());
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  const badge = byId('index-job-status-9');
  return {
    text: badge.textContent!, look: badge.className,
    locked: (byId('index-repo-button-9') as HTMLButtonElement).disabled,
  };
}

/** The job being polled ends, so the button is free for the next one. */
async function endTheJob() {
  submitJson.mockImplementation(async () => ({ ok: true, status: 200, data: { status: 'done' } }));
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
}

describe('index badge of My Repositories', () => {
  it('shows each status of a job in its own way', async () => {
    const texts = new Map<string, string>();
    const looks = new Set<string>();
    for (const status of JOB_STATUSES) {
      const shown = await shownFor(status);
      texts.set(status, shown.text);
      looks.add(shown.look);
      expect(shown.locked, status).toBe(isJobLive(status));
      if (isJobLive(status)) await endTheJob();
    }
    expect(new Set(texts.values()).size).toBe(JOB_STATUSES.length);
    expect(looks.size).toBe(JOB_STATUSES.length);
    for (const status of ['done', 'attention', 'error']) {
      expect(texts.get(status)).not.toBe(texts.get('running'));
    }
  });

  it('shows a status it does not know as it is', async () => {
    expect((await shownFor('paused')).text).toBe('paused');
  });
});
