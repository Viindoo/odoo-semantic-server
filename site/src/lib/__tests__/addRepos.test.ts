// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Tests for the "Add repositories" dialog logic.
 *
 * Business rules under protection:
 *   - A row the server would refuse is shown with its reason and left out; the
 *     rest can still be added: not a URL the server can clone, already in the
 *     profile, listed twice, or a repository name the profile or an earlier row
 *     already uses (a profile holds one repository per name).
 *   - An SSH key is required exactly when a selected URL is an SSH URL by the
 *     server's rule (git@ or ssh://).
 *   - Copying suggests the same profile of the nearest Odoo version.
 */
import { describe, expect, it } from 'vitest';

import {
  MAX_REPOS_PER_ADD, addBlocker, copySources, isRepoUrl, isSshUrl, parseRepoUrls, previewRows, repoName,
  suggestedSource,
} from '../addRepos';
import type { WorkspaceProfile } from '../profileWorkspace';

const A = 'git@git.example.com:acme/a.git';
const B = 'https://git.example.com/acme/b.git';

describe('parseRepoUrls', () => {
  it('reads one URL per line and ignores blank lines and Windows line ends', () => {
    expect(parseRepoUrls(`  ${A}  \r\n\r\n${B}\n`)).toEqual([A, B]);
  });
});

describe('repoName', () => {
  it.each([
    ['git@git.example.com:acme/addons.git', 'addons'],
    ['git@git.example.com:addons', 'addons'],
    ['ssh://git@git.example.com:2222/acme/addons.git/', 'addons'],
    ['https://git.example.com/acme/addons?ref=x#top', 'addons'],
    ['https://git.example.com/', ''],
    ['file:///srv/addons', 'addons'],
  ])('%s -> "%s"', (url, name) => expect(repoName(url)).toBe(name));
});

describe('isRepoUrl', () => {
  it.each([A, B, 'http://git.example.com/a/b', 'ssh://git.example.com/a/b', 'ssh://git@git.example.com:22/a/b',
    'https://bot@git.example.com/a/b', 'git@[2001:db8::1]:a/b'])(
    'accepts %s', (url) => expect(isRepoUrl(url)).toBe(true));

  it.each([
    'acme/addons', 'git clone it', '/srv/addons', 'file:///srv/addons', 'ftp://git.example.com/a/b',
    'git.example.com:a/b', 'https://git.example.com', 'https://git.example.com/',
    'https://git.example.com/a/..', 'git@git.example.com:', 'https://git.example.com/a/.git',
  ])('refuses %s', (url) => expect(isRepoUrl(url)).toBe(false));
});

describe('previewRows', () => {
  const states = (urls: string[], branch: string, existing: { url: string; branch: string }[] = [], off: string[] = []) =>
    previewRows(urls, branch, existing, new Set(off)).map((r) => r.state);
  const OTHER_A = 'git@git.example.com:other/a.git';

  it('gives every row the target branch', () => {
    expect(previewRows([A, B], ' 20.0 ', []).map((r) => r.branch)).toEqual(['20.0', '20.0']);
  });

  it('leaves out a repository the profile already has at that branch', () => {
    expect(states([A, B], '20.0', [{ url: A, branch: '20.0' }])).toEqual(['duplicate', 'new']);
  });

  it('knows the same repository with and without .git or a trailing slash', () => {
    expect(states(['https://git.example.com/acme/b/'], '20.0', [{ url: B, branch: '20.0' }])).toEqual(['duplicate']);
  });

  it('leaves out a name the profile already uses, whatever the owner or the branch, and names the holder', () => {
    const [otherOwner] = previewRows([OTHER_A], '20.0', [{ url: A, branch: '20.0' }]);
    const [otherBranch] = previewRows([A], '20.0', [{ url: A, branch: '19.0' }]);
    expect([otherOwner.state, otherBranch.state]).toEqual(['name_taken', 'name_taken']);
    expect(otherOwner.reason).toContain(A);
    expect(otherBranch.reason).toContain('19.0');
  });

  it('sends only the first of two rows with one name, and names the first', () => {
    const rows = previewRows([A, OTHER_A, B], '20.0', []);
    expect(rows.map((r) => r.state)).toEqual(['new', 'name_taken', 'new']);
    expect(rows[1].reason).toContain(A);
  });

  it('lets the user untick the first to add the second instead', () => {
    expect(states([A, OTHER_A], '20.0', [], [A])).toEqual(['new', 'new']);
  });

  it('sends a repository listed twice once, and nothing that is not a URL', () => {
    expect(states([A, A, 'acme/addons', 'git clone it'], '20.0')).toEqual(['new', 'repeated', 'invalid', 'invalid']);
  });

  it('tells how to write a URL it refuses', () => {
    expect(previewRows(['acme/addons'], '20.0', [])[0].reason).toContain('https://');
  });
});

describe('addBlocker', () => {
  it('requires an SSH key only when a selected URL is an SSH URL', () => {
    expect(isSshUrl(A)).toBe(true);
    expect(isSshUrl('ssh://git@git.example.com/acme/a.git')).toBe(true);
    expect(isSshUrl(B)).toBe(false);
    expect(addBlocker([{ url: B }], '20.0', '')).toBeNull();
    expect(addBlocker([{ url: B }, { url: A }], '20.0', '')).not.toBeNull();
    expect(addBlocker([{ url: B }, { url: A }], '20.0', '1')).toBeNull();
  });

  it('refuses nothing to add, no branch, and more than one request holds', () => {
    expect(addBlocker([], '20.0', '')).not.toBeNull();
    expect(addBlocker([{ url: B }], ' ', '')).not.toBeNull();
    const many = Array.from({ length: MAX_REPOS_PER_ADD + 1 }, () => ({ url: B }));
    expect(addBlocker(many, '20.0', '')).not.toBeNull();
    expect(addBlocker(many.slice(1), '20.0', '')).toBeNull();
  });
});

describe('copy sources', () => {
  const p = (id: number, name: string, version: string, repos = 1): WorkspaceProfile => ({
    id, name, odoo_version: version,
    repos: Array.from({ length: repos }, (_, i) => ({ id: id * 10 + i, url: `${B}${i}`, branch: version, checkout: 'present' as const })),
  });
  const target = p(1, 'acme_20', '20.0', 0);
  const all = [target, p(2, 'acme_9', '9.0'), p(3, 'base_19', '19.0'), p(4, 'acme_19', '19.0'), p(5, 'empty_19', '19.0', 0)];

  it('are the other profiles that have repositories, newest version first', () => {
    expect(copySources(target, all).map((x) => x.name)).toEqual(['acme_19', 'base_19', 'acme_9']);
  });

  it('suggest the same profile of the nearest version, or nothing', () => {
    expect(suggestedSource(target, copySources(target, all))?.name).toBe('acme_19');
    expect(suggestedSource(p(9, 'other_20', '20.0', 0), copySources(target, all))).toBeNull();
  });
});
