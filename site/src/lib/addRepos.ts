// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Logic of the "Add repositories" dialog: from pasted text or another
 * profile's repositories to the rows that are sent.
 */

import { newestVersionFirst, type WorkspaceProfile } from './profileWorkspace';

/** Rows one request accepts (POST /api/repos/profiles/{id}/repos). */
export const MAX_REPOS_PER_ADD = 50;

/** The server's rule for a URL that needs an SSH key. */
export function isSshUrl(url: string): boolean {
  return /^(git@|ssh:\/\/)/.test(url.trim());
}

/**
 * The repository's name: the last part of the URL's path without `.git`. The
 * server clones into a directory of this name, one per profile.
 */
export function repoName(url: string): string {
  const path = url.trim().split(/[?#]/)[0].replace(/^[a-z][a-z0-9+.-]*:\/\/[^/]*/i, '');
  const last = path.replace(/\/+$/, '').split('/').pop() ?? '';
  return (last.split(':').pop() ?? '').replace(/\.git$/, '');
}

/** The server's rule for a URL it can clone. */
export function isRepoUrl(url: string): boolean {
  return /^((https?|ssh):\/\/([^\s/@]+@)?[^\s/@]+\/|git@(\[[\da-fA-F:.]+\]|[^\s/:@[\]]+):)\S+$/.test(url)
    && !['', '.', '..'].includes(repoName(url));
}

/** One URL per line; blank lines are ignored. */
export function parseRepoUrls(text: string): string[] {
  return text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
}

export type PreviewState = 'new' | 'duplicate' | 'repeated' | 'name_taken' | 'invalid';

export interface PreviewRow {
  url: string;
  branch: string;
  /** Only 'new' rows can be sent. */
  state: PreviewState;
  /** Why the row is left out, when its label alone does not say it. */
  reason: string | null;
}

export const PREVIEW_TEXT: Record<PreviewState, string> = {
  new: 'will be added',
  duplicate: 'already in this profile',
  repeated: 'listed twice',
  name_taken: 'name already used',
  invalid: 'not a repository URL',
};

function sameUrl(a: string, b: string): boolean {
  const plain = (url: string) => url.trim().replace(/\/+$/, '').replace(/\.git$/, '');
  return plain(a) === plain(b);
}

/**
 * What each URL becomes when added at `branch` to a profile holding `existing`.
 * A profile holds one repository per name, so a row whose name is taken by the
 * profile, or by an earlier row that is to be sent, is left out; a row in
 * `unchecked` takes no name.
 */
export function previewRows(
  urls: string[],
  branch: string,
  existing: { url: string; branch: string }[],
  unchecked: ReadonlySet<string> = new Set(),
): PreviewRow[] {
  const target = branch.trim();
  const inProfile = new Map(existing.map((r) => [repoName(r.url), r]));
  const listed: string[] = [];
  const sent = new Map<string, string>();

  return urls.map((url) => {
    const row = (state: PreviewState, reason: string | null = null) =>
      ({ url, branch: target, state, reason });
    if (!isRepoUrl(url)) {
      return row('invalid', 'Use https://host/owner/name, ssh://host/owner/name or git@host:owner/name.');
    }
    const name = repoName(url);
    const held = inProfile.get(name);
    if (held) {
      return sameUrl(held.url, url) && held.branch === target
        ? row('duplicate')
        : row('name_taken', `This profile already has ${held.url} (branch ${held.branch}). `
          + `It can hold only one repository named "${name}".`);
    }
    if (listed.some((u) => sameUrl(u, url))) return row('repeated');
    listed.push(url);
    const earlier = sent.get(name);
    if (earlier) {
      return row('name_taken', `${earlier} above is also named "${name}", and a profile can hold only one `
        + 'repository of a name. Untick that one to add this one instead.');
    }
    if (!unchecked.has(url)) sent.set(name, url);
    return row('new');
  });
}

/** Why the rows cannot be sent yet, or null. */
export function addBlocker(
  rows: { url: string }[], branch: string, sshKeyId: string,
): string | null {
  if (rows.length === 0) return 'Select at least one repository to add.';
  if (rows.length > MAX_REPOS_PER_ADD) {
    return `At most ${MAX_REPOS_PER_ADD} repositories can be added at once.`;
  }
  if (!branch.trim()) return 'Enter the branch to add.';
  if (!sshKeyId && rows.some((r) => isSshUrl(r.url))) {
    return 'Choose the SSH key: at least one selected URL is an SSH URL.';
  }
  return null;
}

/** Profiles that have repositories to copy, newest version first. */
export function copySources(
  target: WorkspaceProfile, all: WorkspaceProfile[],
): WorkspaceProfile[] {
  return all.filter((p) => p.id !== target.id && (p.repos?.length ?? 0) > 0)
    .sort((a, b) => newestVersionFirst(a.odoo_version, b.odoo_version)
      || a.name.localeCompare(b.name));
}

/** The same-named profile of the nearest version (acme_19 for acme_20), if any. */
export function suggestedSource(
  target: WorkspaceProfile, sources: WorkspaceProfile[],
): WorkspaceProfile | null {
  const stem = (name: string) => name.replace(/_?\d+$/, '');
  const distance = (p: WorkspaceProfile) =>
    Math.abs(Number(p.odoo_version) - Number(target.odoo_version));
  const same = sources.filter((p) => stem(p.name) === stem(target.name)
    && p.odoo_version !== target.odoo_version);
  return same.sort((a, b) => distance(a) - distance(b))[0] ?? null;
}
