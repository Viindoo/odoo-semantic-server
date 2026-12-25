// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Tests for the Profiles & Repositories view logic.
 *
 * Business rules under protection:
 *   - Profiles are grouped by Odoo version, newest first by number (20.0 before
 *     9.0), a child under its parent; a filtered list keeps every match visible.
 *   - A profile needs attention while a repository is not indexed, its clone or
 *     index failed, or its last run left a note. A run that covers it is work in
 *     progress, not attention.
 *   - The banner never says "indexed" while a repository is unseen by queries,
 *     and an index run in progress always wins.
 *   - "Indexed" never hides a repository that gives queries no module; a
 *     repository whose modules were never recorded is unknown, not empty.
 *   - What is said about clones comes from the checkout the server finds, not
 *     from the last clone's status: a clone that died blocks nothing, keeps
 *     nothing refreshing, and an old failure is no failure once there is a checkout.
 *   - No index run starts on a profile while a clone of it is in progress,
 *     including one just started that holds nothing yet.
 *   - The fetches of an index run are not shown as clones.
 *   - A profile cannot be offered itself or a descendant as its parent.
 */
import { describe, expect, it } from 'vitest';

import type { IndexRun } from '../jobs';
import {
  ancestorsOf,
  cloneFailed,
  cloneProgress,
  cloningBlocker,
  filterProfiles,
  groupByVersion,
  hasLiveWork,
  indexedButEmpty,
  isProfileCloning,
  inheritedFrom,
  parentChoices,
  profileBanner,
  profileHealth,
  profileNeedsAttention,
  repoModules,
  repoShortName,
  steadyCheckouts,
  versionFilters,
  type WorkspaceProfile,
  type WorkspaceRepo,
} from '../profileWorkspace';

let nextId = 100;
function repo(over: Partial<WorkspaceRepo> = {}): WorkspaceRepo {
  nextId += 1;
  return {
    id: nextId, url: `https://git.example.com/acme/addons-${nextId}.git`, branch: '17.0',
    checkout: 'present', clone_status: 'cloned', status: 'indexed', last_indexed_at: '2026-01-01T10:00:00',
    presence_head_sha: 'abc',
    lifecycle_counts: { present: 3, excluded: 1, retired: 0, retire_pending: 0, needs_rewrite: 0 },
    ...over,
  };
}
const fresh = (over: Partial<WorkspaceRepo> = {}) => repo({
  status: 'pending', last_indexed_at: null, checkout: 'missing', clone_status: 'manual', presence_head_sha: null,
  lifecycle_counts: { present: 0, excluded: 0, retired: 0, retire_pending: 0, needs_rewrite: 0 },
  ...over,
});
function profile(id: number, name: string, version: string, over: Partial<WorkspaceProfile> = {}): WorkspaceProfile {
  return { id, name, odoo_version: version, parent_profile_id: null, tenant_id: null, repos: [], ...over };
}
const run = (over: Partial<IndexRun> = {}): IndexRun => ({
  job_id: 12, job_label: 'acme_17', started_at: '2026-01-02T00:00:00+00:00', covers_repo: true, ...over,
});

const base17 = profile(1, 'base_17', '17.0', { repos: [repo()] });
const std17 = profile(2, 'std_17', '17.0', { parent_profile_id: 1, repos: [repo(), repo()] });
const team17 = profile(3, 'team_17', '17.0', { parent_profile_id: 2 });
const base9 = profile(4, 'base_9', '9.0', { repos: [repo()] });
const base20 = profile(5, 'base_20', '20.0', { repos: [repo()] });
const all = [team17, base9, std17, base20, base17];

const layout = (shown: WorkspaceProfile[]) => groupByVersion(shown, all)
  .map((g) => [g.version, g.rows.map((r) => `${'>'.repeat(r.depth)}${r.profile.name}`)]);

describe('grouping', () => {
  it('lists versions newest first by number, children under their parent', () => {
    expect(layout(all)).toEqual([
      ['20.0', ['base_20']],
      ['17.0', ['base_17', '>std_17', '>>team_17']],
      ['9.0', ['base_9']],
    ]);
  });

  it('puts a match under its nearest listed ancestor when the parent is filtered out', () => {
    expect(layout([base17, team17])).toEqual([['17.0', ['base_17', '>team_17']]]);
    expect(layout([team17])).toEqual([['17.0', ['team_17']]]);
  });

  it('still lists every profile of a corrupt parent cycle', () => {
    const a = profile(8, 'a', '17.0', { parent_profile_id: 9 });
    const b = profile(9, 'b', '17.0', { parent_profile_id: 8 });
    expect(groupByVersion([a, b])[0].rows.map((r) => r.profile.name).sort()).toEqual(['a', 'b']);
  });
});

describe('hierarchy', () => {
  it('names the ancestor chain root first and what each ancestor brings', () => {
    expect(ancestorsOf(team17, all).map((p) => p.name)).toEqual(['base_17', 'std_17']);
    expect(inheritedFrom(team17, all).map((x) => [x.profile.name, x.count]))
      .toEqual([['std_17', 2], ['base_17', 1]]);
  });

  it('offers only same-version profiles that are not below the profile', () => {
    expect(parentChoices(base17, all)).toEqual([]);
    expect(parentChoices(team17, all).map((p) => p.name).sort()).toEqual(['base_17', 'std_17']);
  });
});

describe('filters', () => {
  it('searches profile names and repository URLs, ignoring case', () => {
    const shop = profile(6, 'shop', '17.0', { repos: [repo({ url: 'git@git.example.com:Acme/Webshop.git' })] });
    expect(filterProfiles([...all, shop], 'all', 'STD').map((p) => p.name)).toEqual(['std_17']);
    expect(filterProfiles([...all, shop], 'all', 'webshop').map((p) => p.name)).toEqual(['shop']);
  });

  it('keeps every version reachable when old ones share one filter', () => {
    const many = ['20.0', '19.0', '18.0', '17.0', '16.0', '9.0'].map((v, i) => profile(i + 1, `p${v}`, v));
    const filters = versionFilters(many);
    expect(filters.map((f) => f.versions)).toEqual([['20.0'], ['19.0'], ['18.0'], ['17.0'], ['16.0', '9.0']]);
    expect(filterProfiles(many, filters[4].id, '').map((p) => p.odoo_version)).toEqual(['16.0', '9.0']);
  });

  it('keeps only profiles to act on under "needs attention"', () => {
    const bad = profile(7, 'bad', '17.0', { repos: [repo(), fresh()] });
    expect(filterProfiles([...all, bad], 'attention', '')).toEqual([bad]);
  });
});

describe('needs attention', () => {
  it.each([
    ['never indexed', fresh()],
    ['a failed index run', repo({ status: 'error', error_msg: 'x' })],
    ['a failed clone', repo({ checkout: 'missing', clone_status: 'error' })],
    ['a checkout that is gone', repo({ checkout: 'unavailable' })],
    ['a note of the last run', repo({ lifecycle_attention: 'look' })],
    ['a note whose text is hidden from the viewer', repo({ lifecycle_attention_at: '2026-01-01' })],
  ])('for %s', (_why, r) => {
    const p = profile(1, 'p', '17.0', { repos: [repo(), r] });
    expect(profileNeedsAttention(p)).toBe(true);
    expect(profileHealth(p)).toBe('attention');
  });

  it('not for an indexed profile, an empty one, or one being indexed', () => {
    expect(profileHealth(base17)).toBe('ok');
    expect(profileHealth(profile(1, 'p', '17.0'))).toBe('empty');
    const running = profile(1, 'p', '17.0', { repos: [fresh({ index_run: run() })] });
    expect(profileNeedsAttention(running)).toBe(false);
    expect(profileHealth(running)).toBe('indexing');
  });
});

describe('profileBanner', () => {
  const banner = (...repos: WorkspaceRepo[]) => profileBanner(profile(1, 'p', '17.0', { repos }));

  it('asks for repositories on an empty profile', () => {
    expect(banner()).toEqual({ kind: 'empty' });
  });

  it('counts the repositories queries do not see', () => {
    expect(banner(repo(), fresh(), fresh())).toMatchObject({
      kind: 'needs_indexing', total: 3, unseen: 2, failed: 0,
    });
  });

  it('tells a failed re-index (still visible) from a repository never indexed', () => {
    const reindexFailed = repo({ status: 'error', error_msg: 'x' });
    expect(banner(repo(), reindexFailed)).toMatchObject({ kind: 'needs_indexing', unseen: 0, failed: 1 });
    expect(banner(repo(), { ...reindexFailed, last_indexed_at: null }))
      .toMatchObject({ kind: 'needs_indexing', unseen: 1, failed: 1 });
  });

  it('shows the run in progress, and how many repositories it misses', () => {
    expect(banner(
      repo({ index_run: run() }),
      fresh({ index_run: run({ covers_repo: false }) }),
    )).toMatchObject({ kind: 'indexing', run: { job_id: 12 }, uncovered: 1 });
  });

  it('sums an indexed profile: latest run, usable and excluded modules', () => {
    expect(banner(
      repo({ last_indexed_at: '2026-01-01T10:00:00' }),
      repo({ last_indexed_at: '2026-01-03T10:00:00' }),
    )).toEqual({
      kind: 'indexed', total: 2, lastIndexedAt: '2026-01-03T10:00:00',
      modules: { present: 6, excluded: 2 },
    });
  });

  it('claims no module count when none could be read', () => {
    expect(banner(repo({ lifecycle_counts: null }))).toMatchObject({ kind: 'indexed', modules: null });
  });
});

describe('modules of a repository', () => {
  const none = { present: 0, excluded: 0, retired: 0, retire_pending: 0, needs_rewrite: 0 };

  it('flags an indexed repository none of whose modules is usable', () => {
    const r = repo({ lifecycle_counts: { ...none, excluded: 47 } });
    expect(repoModules(r)).toEqual({ present: 0, total: 47 });
    expect(indexedButEmpty(r)).toBe(true);
    expect(indexedButEmpty(repo({ lifecycle_counts: none }))).toBe(true);
    expect(indexedButEmpty(repo())).toBe(false);
  });

  it('does not call a repository empty when its modules were never recorded', () => {
    const r = repo({ lifecycle_counts: none, presence_head_sha: null });
    expect(repoModules(r)).toBeNull();
    expect(indexedButEmpty(r)).toBe(false);
  });
});

describe('repoShortName', () => {
  it.each([
    ['git@git.example.com:Acme/addons.git', 'Acme/addons'],
    ['ssh://git@git.example.com:2222/Acme/addons.git', 'Acme/addons'],
    ['https://git.example.com/group/Acme/addons/', 'Acme/addons'],
    ['file:///srv/addons', 'srv/addons'],
  ])('%s -> %s', (url, name) => expect(repoShortName(url)).toBe(name));
});

describe('live work', () => {
  it('is a clone or an index run in progress in any profile', () => {
    expect(hasLiveWork(all)).toBe(false);
    expect(hasLiveWork([base17, profile(9, 'x', '17.0', { repos: [repo({ checkout: 'cloning' })] })])).toBe(true);
    expect(hasLiveWork([profile(9, 'x', '17.0', { repos: [repo({ index_run: run() })] })])).toBe(true);
  });

  it('is not a clone whose process died: its row still says pending, nothing holds the repository', () => {
    expect(hasLiveWork([profile(9, 'x', '17.0', { repos: [fresh({ clone_status: 'pending' })] })])).toBe(false);
  });
});

describe('a failed clone', () => {
  it('counts only while there is no checkout', () => {
    expect(cloneFailed(fresh({ clone_status: 'error' }))).toBe(true);
    expect(cloneFailed(repo({ clone_status: 'error' }))).toBe(false);
    expect(profileNeedsAttention(profile(9, 'x', '17.0', { repos: [repo({ clone_status: 'error' })] }))).toBe(false);
  });
});

describe('cloneProgress', () => {
  const repos = [
    fresh({ id: 1, checkout: 'present', clone_status: 'cloned' }),
    fresh({ id: 2, checkout: 'cloning', clone_status: 'pending' }),
    fresh({ id: 3, clone_status: 'error' }), fresh({ id: 4, checkout: 'present' }),
  ];
  const started = (settled: boolean) => ({
    profileId: 1, before: new Map([[1, 'manual'], [2, 'manual'], [3, 'error']]), settled,
  });

  it('counts only the clones that were started', () => {
    expect(cloneProgress(started(true), repos)).toEqual({ total: 3, cloned: 1, running: 1, failed: 1 });
  });

  it('does not report an old failure as the result while the retry is starting', () => {
    expect(cloneProgress(started(false), repos)).toMatchObject({ running: 2, failed: 0 });
  });
});

describe('indexing waits for clones', () => {
  const cloning = profile(20, 'cloning_17', '17.0', { repos: [repo(), fresh({ checkout: 'cloning' })] });
  const waiting = fresh();
  const idle = profile(21, 'idle_17', '17.0', { repos: [waiting] });
  const started = (settled: boolean) => ({ profileId: 21, before: new Map([[waiting.id, 'manual']]), settled });

  it('is refused naming only the profiles with a clone in progress', () => {
    expect(cloningBlocker([idle, cloning], null)).toContain('cloning_17');
    expect(cloningBlocker([idle, cloning], null)).not.toContain('idle_17');
  });

  it('is allowed when nothing holds a repository, whatever its row says about the last clone', () => {
    const rows = [fresh({ clone_status: 'error' }), fresh({ clone_status: 'pending' }), repo({ clone_status: 'pending' })];
    expect(cloningBlocker([idle, profile(22, 'stale_17', '17.0', { repos: rows })], null)).toBeNull();
  });

  it('counts clones just started, until they had time to take their repository', () => {
    expect(isProfileCloning(idle, started(false))).toBe(true);
    expect(isProfileCloning(idle, started(true))).toBe(false);
    expect(isProfileCloning(base17, started(false))).toBe(false);
  });

  it('does not take the fetch of an index run for a clone', () => {
    const running = profile(23, 'running_17', '17.0', { repos: [repo({ checkout: 'cloning', index_run: run() })] });
    expect(isProfileCloning(running, null)).toBe(false);
  });
});

describe('steadyCheckouts', () => {
  const shown = (was: Partial<WorkspaceRepo>, now: Partial<WorkspaceRepo>) => {
    const id = 77;
    const before = profile(1, 'p', '17.0', { repos: [repo({ id, ...was })] });
    const after = profile(1, 'p', '17.0', { repos: [repo({ id, ...now })] });
    return steadyCheckouts([before], [after])[0].repos![0].checkout;
  };

  it('keeps a checkout shown while an index run updates it', () => {
    expect(shown({ checkout: 'present' }, { checkout: 'cloning', index_run: run() })).toBe('present');
  });

  it('shows the first clone an index run makes, and any clone outside a run', () => {
    expect(shown({ checkout: 'missing' }, { checkout: 'cloning', index_run: run() })).toBe('cloning');
    expect(shown({ checkout: 'present' }, { checkout: 'cloning' })).toBe('cloning');
  });
});
