// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * View logic of the admin Profiles & Repositories page: how the profiles of
 * GET /api/repos/profiles are grouped, filtered and summarised. No DOM, no
 * fetch; the indexing state of one repository is `repoIndexState` (jobs.ts).
 */

import { repoIndexState, type IndexRun, type RepoIndexFields } from './jobs';
import type { LifecycleCounts } from './lifecycle';
import { parseInstant } from './time';

/**
 * 'missing': there is none and the next index run clones it. 'cloning': a git
 * operation holds the repository now, a clone or the short fetch of an index
 * run. 'unavailable': there is none and only a person can bring it back.
 */
export type Checkout = 'present' | 'missing' | 'cloning' | 'unavailable';

export interface WorkspaceRepo extends RepoIndexFields {
  id: number;
  url: string;
  branch: string;
  /** null for a viewer who may not see server paths. */
  local_path?: string | null;
  ssh_key_id?: number | null;
  /** What the server finds on disk and in its locks. */
  checkout: Checkout;
  /** Only read as the outcome of the last clone ('error'), never as the state of the checkout. */
  clone_status?: string | null;
  clone_error_msg?: string | null;
  head_sha?: string | null;
  /** The commit the module ledger last reflected; null: never recorded. */
  presence_head_sha?: string | null;
  lifecycle_counts?: LifecycleCounts | null;
  lifecycle_attention?: string | null;
  lifecycle_attention_at?: string | null;
}

export interface WorkspaceProfile {
  id: number;
  name: string;
  odoo_version: string;
  description?: string | null;
  parent_profile_id?: number | null;
  tenant_id?: number | null;
  repos?: WorkspaceRepo[];
}

/** GET /api/repos/profiles. */
export interface ProfilesPayload {
  profiles: WorkspaceProfile[];
  error?: string | null;
  all_job_id?: number | null;
  all_job_status?: string | null;
}

export function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

export const repoCount = (n: number): string => plural(n, 'repository', 'repositories');

/** Numeric order, newest first: 20.0 before 9.0. Malformed values come last. */
export function newestVersionFirst(a: string, b: string): number {
  const key = (v: string) => {
    const [major, minor] = v.split('.').map(Number);
    return Number.isFinite(major) ? major * 1000 + (minor || 0) : -1;
  };
  return key(b) - key(a) || a.localeCompare(b);
}

/** "Org/repo" of a git URL; the URL itself when it has no path to shorten. */
export function repoShortName(url: string): string {
  const path = url.trim().replace(/\/+$/, '').replace(/\.git$/, '')
    .replace(/^[a-z][a-z0-9+.-]*:\/\/[^/]*\//i, '')
    .replace(/^[^/@\s]+@[^:/\s]+:/, '');
  return path.split('/').filter(Boolean).slice(-2).join('/') || url;
}

// --- One repository ---------------------------------------------------------

export interface ModuleCounts {
  present: number;
  /** Modules found in the repository: present and excluded. */
  total: number;
}

/** null while nothing recorded the repository's modules yet. */
export function repoModules(repo: WorkspaceRepo): ModuleCounts | null {
  const c = repo.lifecycle_counts;
  if (!c) return null;
  const total = c.present + c.excluded;
  if (total === 0 && !repo.presence_head_sha) return null;
  return { present: c.present, total };
}

/** Indexed, yet no module of it is available to a query. */
export function indexedButEmpty(repo: WorkspaceRepo): boolean {
  return repoIndexState(repo).kind === 'indexed' && repoModules(repo)?.present === 0;
}

export function hasLifecycleAttention(repo: WorkspaceRepo): boolean {
  return Boolean(repo.lifecycle_attention || repo.lifecycle_attention_at);
}

/** There is no checkout because the last clone failed. */
export function cloneFailed(repo: WorkspaceRepo): boolean {
  return repo.checkout === 'missing' && repo.clone_status === 'error';
}

/** Not indexed, no usable checkout, a failed index run, or a note the last run left. */
export function repoNeedsAttention(repo: WorkspaceRepo): boolean {
  const kind = repoIndexState(repo).kind;
  return kind === 'not_indexed' || kind === 'failed' || cloneFailed(repo)
    || repo.checkout === 'unavailable' || hasLifecycleAttention(repo);
}

// --- One profile ------------------------------------------------------------

export function profileNeedsAttention(p: WorkspaceProfile): boolean {
  return (p.repos ?? []).some(repoNeedsAttention);
}

export type ProfileHealth = 'indexing' | 'attention' | 'empty' | 'ok';

export const PROFILE_HEALTH_TEXT: Record<ProfileHealth, string> = {
  indexing: 'Indexing',
  attention: 'Needs attention',
  empty: 'No repositories',
  ok: 'Indexed',
};

/** The list's status dot. */
export function profileHealth(p: WorkspaceProfile): ProfileHealth {
  const repos = p.repos ?? [];
  if (repos.length === 0) return 'empty';
  if (repos.some((r) => r.index_run)) return 'indexing';
  return repos.some(repoNeedsAttention) ? 'attention' : 'ok';
}

export type ProfileBanner =
  | { kind: 'empty' }
  | {
      kind: 'indexing';
      run: IndexRun;
      /** Repositories the run does not include (added after it started). */
      uncovered: number;
    }
  | {
      kind: 'needs_indexing';
      total: number;
      /** Never indexed: queries do not see them. */
      unseen: number;
      /** The last run failed on them (some may also be `unseen`). */
      failed: number;
    }
  | {
      kind: 'indexed';
      total: number;
      lastIndexedAt: string | null;
      /** null when no repository's modules are recorded. */
      modules: { present: number; excluded: number } | null;
    };

/** The one status of a profile, worst first. */
export function profileBanner(p: WorkspaceProfile): ProfileBanner {
  const repos = p.repos ?? [];
  if (repos.length === 0) return { kind: 'empty' };

  const run = repos.find((r) => r.index_run)?.index_run;
  if (run) {
    return {
      kind: 'indexing', run,
      uncovered: repos.filter((r) => r.index_run && !r.index_run.covers_repo).length,
    };
  }

  const states = repos.map((r) => repoIndexState(r));
  const unseen = states.filter((s) => !s.lastIndexedAt).length;
  const failed = states.filter((s) => s.kind === 'failed').length;
  if (unseen > 0 || failed > 0) {
    return { kind: 'needs_indexing', total: repos.length, unseen, failed };
  }

  const counts = repos.map(repoModules).filter((c): c is ModuleCounts => c !== null);
  return {
    kind: 'indexed',
    total: repos.length,
    lastIndexedAt: latestTimestamp(repos.map((r) => r.last_indexed_at)),
    modules: counts.length === 0 ? null : {
      present: counts.reduce((n, c) => n + c.present, 0),
      excluded: counts.reduce((n, c) => n + c.total - c.present, 0),
    },
  };
}

function latestTimestamp(values: (string | null | undefined)[]): string | null {
  let best: string | null = null;
  for (const v of values) {
    if (v && (best === null || parseInstant(v) > parseInstant(best))) best = v;
  }
  return best;
}

// --- Hierarchy --------------------------------------------------------------

/** Ancestors of a profile, root first (a parent the viewer cannot see ends the chain). */
export function ancestorsOf(p: WorkspaceProfile, all: WorkspaceProfile[]): WorkspaceProfile[] {
  const byId = new Map(all.map((x) => [x.id, x]));
  const seen = new Set([p.id]);
  const chain: WorkspaceProfile[] = [];
  let parent = byId.get(p.parent_profile_id ?? -1);
  while (parent && !seen.has(parent.id)) {
    seen.add(parent.id);
    chain.unshift(parent);
    parent = byId.get(parent.parent_profile_id ?? -1);
  }
  return chain;
}

export function childrenOf(p: WorkspaceProfile, all: WorkspaceProfile[]): WorkspaceProfile[] {
  return all.filter((x) => x.parent_profile_id === p.id);
}

/** Same version, not the profile itself and not one of its descendants. */
export function parentChoices(p: WorkspaceProfile, all: WorkspaceProfile[]): WorkspaceProfile[] {
  return all.filter((x) => x.id !== p.id && x.odoo_version === p.odoo_version
    && !ancestorsOf(x, all).some((a) => a.id === p.id));
}

/** Ancestors that bring repositories, nearest first. */
export function inheritedFrom(
  p: WorkspaceProfile, all: WorkspaceProfile[],
): { profile: WorkspaceProfile; count: number }[] {
  return ancestorsOf(p, all).reverse()
    .map((profile) => ({ profile, count: profile.repos?.length ?? 0 }))
    .filter((x) => x.count > 0);
}

export interface ProfileRow {
  profile: WorkspaceProfile;
  /** Indentation: listed ancestors above it in the same version group. */
  depth: number;
}

export interface VersionGroup {
  version: string;
  rows: ProfileRow[];
}

/**
 * The profiles of `shown`, grouped by Odoo version (newest first), each child
 * under its nearest shown ancestor. `all` gives the hierarchy, so a filtered
 * list still indents correctly.
 */
export function groupByVersion(
  shown: WorkspaceProfile[], all: WorkspaceProfile[] = shown,
): VersionGroup[] {
  const versions = [...new Set(shown.map((p) => p.odoo_version))].sort(newestVersionFirst);
  return versions.map((version) => {
    const members = shown.filter((p) => p.odoo_version === version);
    const ids = new Set(members.map((p) => p.id));
    const under = new Map<number | null, WorkspaceProfile[]>();
    for (const p of members) {
      // In a corrupt parent cycle every member has an ancestor and none is a
      // root; they are appended below instead of vanishing.
      const above = ancestorsOf(p, all).reverse().find((a) => ids.has(a.id))?.id ?? null;
      under.set(above, [...(under.get(above) ?? []), p]);
    }
    const rows: ProfileRow[] = [];
    const placed = new Set<number>();
    const place = (p: WorkspaceProfile, depth: number) => {
      if (placed.has(p.id)) return;
      placed.add(p.id);
      rows.push({ profile: p, depth });
      for (const child of under.get(p.id) ?? []) place(child, depth + 1);
    };
    for (const root of under.get(null) ?? []) place(root, 0);
    for (const p of members) place(p, 0);
    return { version, rows };
  });
}

// --- Filters ----------------------------------------------------------------

export interface VersionFilter {
  id: string;
  label: string;
  versions: string[];
}

/** One filter per version for the newest `single`, then one for all older ones. */
export function versionFilters(profiles: WorkspaceProfile[], single = 4): VersionFilter[] {
  const versions = [...new Set(profiles.map((p) => p.odoo_version))].sort(newestVersionFirst);
  if (versions.length < 2) return [];
  const one = (v: string) => ({ id: v, label: v, versions: [v] });
  if (versions.length <= single + 1) return versions.map(one);
  const older = versions.slice(single);
  return [
    ...versions.slice(0, single).map(one),
    { id: 'older', label: `${older[0]} and older`, versions: older },
  ];
}

/** 'all', 'attention', or the id of a VersionFilter. */
export function filterProfiles(
  profiles: WorkspaceProfile[], filter: string, text: string,
): WorkspaceProfile[] {
  const versions = versionFilters(profiles).find((f) => f.id === filter)?.versions;
  const needle = text.trim().toLowerCase();
  return profiles.filter((p) =>
    (filter !== 'attention' || profileNeedsAttention(p))
    && (!versions || versions.includes(p.odoo_version))
    && (needle === '' || p.name.toLowerCase().includes(needle)
      || (p.repos ?? []).some((r) => r.url.toLowerCase().includes(needle))));
}

// --- Live state -------------------------------------------------------------

/** A clone or an index run is in progress: the page keeps refreshing. */
export function hasLiveWork(profiles: WorkspaceProfile[]): boolean {
  return profiles.some((p) => (p.repos ?? []).some(
    (r) => r.checkout === 'cloning' || Boolean(r.index_run)));
}

export interface CloneProgress {
  total: number;
  cloned: number;
  failed: number;
  running: number;
}

/** Clones the page started for a profile with "Clone all pending". */
export interface StartedClones {
  profileId: number;
  /** Repository id -> its clone status when they were started. */
  before: ReadonlyMap<number, string | null>;
  /** Every clone process has had time to take its repository. */
  settled: boolean;
}

/**
 * How far they are. Until `settled`, a repository on which nothing changed yet
 * counts as running: a clone process takes a moment to start.
 */
export function cloneProgress(started: StartedClones, repos: WorkspaceRepo[]): CloneProgress {
  const out: CloneProgress = { total: 0, cloned: 0, failed: 0, running: 0 };
  for (const repo of repos) {
    if (!started.before.has(repo.id)) continue;
    const unchanged = started.before.get(repo.id) === (repo.clone_status ?? null);
    out.total += 1;
    if (repo.checkout === 'present') out.cloned += 1;
    else if (repo.checkout === 'cloning' || (unchanged && !started.settled)) out.running += 1;
    else out.failed += 1;
  }
  return out;
}

/**
 * Clones of the profile are in progress, or were just started here. Not while
 * an index run is shown: its own fetches hold the repositories for a moment.
 */
export function isProfileCloning(p: WorkspaceProfile, started: StartedClones | null): boolean {
  const repos = p.repos ?? [];
  if (repos.some((r) => r.index_run)) return false;
  return repos.some((r) => r.checkout === 'cloning')
    || (started?.profileId === p.id && cloneProgress(started, repos).running > 0);
}

/**
 * `next` with the fetches of a running index run left out: a repository that
 * had a checkout keeps it while the run holds the repository to update it.
 */
export function steadyCheckouts(
  previous: WorkspaceProfile[], next: WorkspaceProfile[],
): WorkspaceProfile[] {
  const present = new Set(previous.flatMap((p) => p.repos ?? [])
    .filter((r) => r.checkout === 'present').map((r) => r.id));
  return next.map((p) => ({
    ...p,
    repos: (p.repos ?? []).map((r) => (
      r.checkout === 'cloning' && r.index_run && present.has(r.id)
        ? { ...r, checkout: 'present' as const } : r)),
  }));
}

/**
 * Why no index run may start on these profiles now, or null. An index run
 * passes over a repository whose clone is in progress, so it would end without
 * having indexed it.
 */
export function cloningBlocker(
  profiles: WorkspaceProfile[], started: StartedClones | null,
): string | null {
  const names = profiles.filter((p) => isProfileCloning(p, started)).map((p) => p.name);
  if (names.length === 0) return null;
  return `Repositories of ${names.join(', ')} are still being cloned. Index when they have finished.`;
}
