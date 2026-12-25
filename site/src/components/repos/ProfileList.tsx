// SPDX-License-Identifier: AGPL-3.0-or-later
// The left side of the page: every profile, grouped by Odoo version.
import { useEffect, useRef, useState, type MouseEvent } from 'react';
import {
  PROFILE_HEALTH_TEXT,
  filterProfiles,
  groupByVersion,
  profileHealth,
  profileNeedsAttention,
  repoCount,
  versionFilters,
  type ProfileHealth,
  type WorkspaceProfile,
} from '../../lib/profileWorkspace';

const DOT: Record<ProfileHealth, string> = {
  indexing: 'bg-viindoo-info animate-pulse',
  attention: 'bg-viindoo-warning',
  empty: 'bg-white border border-gray-400',
  ok: 'bg-viindoo-success',
};

export const profileHref = (name: string) => `?profile=${encodeURIComponent(name)}`;

export default function ProfileList({ profiles, selectedId, onSelect }: {
  profiles: WorkspaceProfile[];
  selectedId: number | null;
  onSelect: (name: string) => void;
}) {
  const [text, setText] = useState('');
  const [filter, setFilter] = useState('all');
  const scroller = useRef<HTMLDivElement>(null);

  // A profile opened by link may be far down: bring its row into the list's
  // own view, without moving the page.
  useEffect(() => {
    const box = scroller.current;
    const row = box?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!box || !row) return;
    const top = row.getBoundingClientRect().top - box.getBoundingClientRect().top;
    if (top < 0 || top + row.offsetHeight > box.clientHeight) {
      box.scrollTop += top - box.clientHeight / 2;
    }
  }, [selectedId]);

  const filters = [
    { id: 'all', label: 'All' },
    { id: 'attention', label: `Needs attention ${profiles.filter(profileNeedsAttention).length}` },
    ...versionFilters(profiles),
  ];
  const groups = groupByVersion(filterProfiles(profiles, filter, text), profiles);

  function select(e: MouseEvent, name: string) {
    // A modified click keeps the browser's own link behaviour (new tab).
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    onSelect(name);
  }

  return (
    <nav
      aria-label="Profiles"
      data-testid="profile-list"
      className="bg-white rounded-xl border border-gray-200 shadow-sm overflow-hidden flex flex-col max-h-80 lg:max-h-[calc(100vh-12rem)] lg:sticky lg:top-0"
    >
      <input
        type="search"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Search profile or repository..."
        aria-label="Search profile or repository"
        data-testid="profile-search"
        className="w-full px-3 py-2.5 text-sm text-gray-900 border-b border-gray-200 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-viindoo-primary-deep"
      />
      <div className="flex flex-wrap gap-1.5 px-3 py-2 border-b border-gray-200" role="group" aria-label="Filter profiles">
        {filters.map((f) => (
          <button
            key={f.id}
            type="button"
            aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}
            data-testid={`profile-filter-${f.id}`}
            className={`text-xs rounded-full border px-2.5 py-0.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-viindoo-primary-deep ${filter === f.id ? 'bg-viindoo-dark border-viindoo-dark text-white' : 'bg-white border-gray-300 text-gray-700 hover:bg-gray-50'}`}
          >{f.label}</button>
        ))}
      </div>
      <div ref={scroller} className="relative overflow-y-auto min-h-0">
        {groups.length === 0 && (
          <p data-testid="profile-list-no-match" className="px-3 py-6 text-sm text-gray-500 text-center">
            No profile matches.
          </p>
        )}
        {groups.map((g) => (
          <section key={g.version} aria-label={`Odoo ${g.version}`} data-testid="profile-version-group" data-version={g.version}>
            <h3 className="sticky top-0 bg-gray-50 text-xs font-medium uppercase tracking-wide text-gray-500 px-3 py-1.5">
              Odoo {g.version}
            </h3>
            {g.rows.map(({ profile: p, depth }) => {
              const health = profileHealth(p);
              const selected = p.id === selectedId;
              const count = p.repos?.length ?? 0;
              return (
                <a
                  key={p.id}
                  href={profileHref(p.name)}
                  onClick={(e) => select(e, p.name)}
                  aria-current={selected ? 'page' : undefined}
                  title={`${p.name}: ${PROFILE_HEALTH_TEXT[health]}, ${repoCount(count)}`}
                  data-testid="profile-row"
                  data-profile-id={p.id}
                  data-depth={depth}
                  data-health={health}
                  style={{ paddingLeft: `${0.75 + depth}rem` }}
                  className={`flex items-center gap-2 pr-3 py-1.5 text-sm border-t border-gray-100 border-l-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-viindoo-primary-deep ${selected ? 'bg-viindoo-primary/10 border-l-viindoo-primary font-medium text-gray-900' : 'border-l-transparent text-gray-700 hover:bg-gray-50'}`}
                >
                  <span aria-hidden="true" className={`w-2 h-2 rounded-full flex-shrink-0 ${DOT[health]}`} />
                  <span className="truncate flex-1 min-w-0">{p.name}</span>
                  <span className="sr-only">{PROFILE_HEALTH_TEXT[health]}</span>
                  <span className="text-xs text-gray-500">{count}</span>
                </a>
              );
            })}
          </section>
        ))}
      </div>
    </nav>
  );
}
