// SPDX-License-Identifier: AGPL-3.0-or-later
// The one status of the selected profile, with its one "Index profile" action.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { isJobLive, runText } from '../../lib/jobs';
import {
  cloneFailed,
  hasLifecycleAttention,
  profileBanner,
  repoCount,
  type CloneProgress,
  type ProfileBanner,
  type WorkspaceProfile,
} from '../../lib/profileWorkspace';
import type { JobView } from './useLive';
import Time from '../Time';
import { BTN_PRIMARY, LINK } from './ui';

export interface IndexOptions {
  full: boolean;
  noEmbed: boolean;
  maxWorkers: string;
}

export const DEFAULT_INDEX_OPTIONS: IndexOptions = { full: false, noEmbed: false, maxWorkers: '1' };

/** Request fields of an index run (the API takes strings, "" = off). */
export function indexBody(o: IndexOptions): Record<string, string> {
  const body: Record<string, string> = { max_workers: o.maxWorkers || '1' };
  if (o.full) body.full = '1';
  if (o.noEmbed) body.no_embed = '1';
  return body;
}

export function IndexOptionFields({ value, onChange, prefix }: {
  value: IndexOptions; onChange: (v: IndexOptions) => void; prefix: string;
}) {
  return (
    <div className="space-y-3 text-sm text-gray-700">
      <label className="flex items-start gap-2">
        <input
          type="checkbox"
          checked={value.full}
          onChange={(e) => onChange({ ...value, full: e.target.checked })}
          data-testid={`${prefix}-full-checkbox`}
          className="mt-0.5 w-4 h-4 flex-shrink-0 rounded border-gray-300"
        />
        <span>
          Full reindex
          <span className="block text-xs text-gray-500">
            Read every module again, changed or not. Renamed and deleted modules are cleaned up by
            every run, so this is not needed for them.
          </span>
        </span>
      </label>
      <label className="flex items-start gap-2">
        <input
          type="checkbox"
          checked={value.noEmbed}
          onChange={(e) => onChange({ ...value, noEmbed: e.target.checked })}
          data-testid={`${prefix}-no-embed-checkbox`}
          className="mt-0.5 w-4 h-4 flex-shrink-0 rounded border-gray-300"
        />
        <span>
          Skip embeddings
          <span className="block text-xs text-gray-500">Faster, but example search does not see the changes.</span>
        </span>
      </label>
      <label className="flex items-center gap-2">
        <input
          type="number"
          min={1}
          max={8}
          required
          value={value.maxWorkers}
          onChange={(e) => onChange({ ...value, maxWorkers: e.target.value })}
          data-testid={`${prefix}-max-workers`}
          className="w-16 border border-gray-300 rounded-lg px-2 py-1 text-sm text-center"
        />
        <span>repositories at the same time (1-8)</span>
      </label>
    </div>
  );
}

function IndexButton({ starting, onIndex }: {
  starting: boolean; onIndex: (o: IndexOptions) => void;
}) {
  const [open, setOpen] = useState(false);
  const [options, setOptions] = useState(DEFAULT_INDEX_OPTIONS);
  const root = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(e: MouseEvent) {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key !== 'Escape') return;
      setOpen(false);
      toggle.current?.focus();
    }
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <div ref={root} className="relative flex">
      <button
        type="button"
        disabled={starting}
        onClick={() => { setOpen(false); onIndex(DEFAULT_INDEX_OPTIONS); }}
        data-testid="index-profile-button"
        className={`${BTN_PRIMARY} rounded-r-none`}
      >{starting ? 'Starting...' : 'Index profile'}</button>
      <button
        ref={toggle}
        type="button"
        disabled={starting}
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label="Index options"
        title="Index options"
        data-testid="index-profile-options"
        className={`${BTN_PRIMARY} rounded-l-none border-l-white/60 px-2`}
      ><span aria-hidden="true">&#9662;</span></button>
      {open && (
        <form
          data-testid="index-profile-options-panel"
          onSubmit={(e) => { e.preventDefault(); setOpen(false); onIndex(options); }}
          className="absolute right-0 top-full mt-2 z-20 w-72 rounded-xl bg-white shadow-lg ring-1 ring-black/10 p-4 space-y-4"
        >
          <IndexOptionFields value={options} onChange={setOptions} prefix="index-profile" />
          <button type="submit" data-testid="index-profile-start" className={`${BTN_PRIMARY} w-full`}>
            Index with these options
          </button>
        </form>
      )}
    </div>
  );
}

const LOOK: Record<ProfileBanner['kind'], string> = {
  empty: 'bg-gray-50 border-gray-200 text-gray-700',
  indexing: 'bg-viindoo-info/10 border-viindoo-info/30 text-viindoo-dark',
  needs_indexing: 'bg-amber-50 border-amber-300 text-amber-900',
  indexed: 'bg-green-50 border-green-200 text-green-900',
};

function JobLink({ id, children }: { id: number; children: ReactNode }) {
  return <a href={`/admin/operations#job-${id}`} className={LINK} data-testid="banner-job-link">{children}</a>;
}

function needsIndexingText(b: Extract<ProfileBanner, { kind: 'needs_indexing' }>): ReactNode {
  return (
    <>
      {b.unseen > 0 && (
        <>
          <strong>{b.unseen} of {repoCount(b.total)} not indexed yet.</strong>{' '}
          Queries on this profile do not see {b.unseen === 1 ? 'it' : 'them'} until the profile is indexed.
        </>
      )}
      {b.failed > 0 && (
        <>
          {b.unseen > 0 && ' '}
          <strong>The last index run failed on {repoCount(b.failed)}.</strong>{' '}
          Open the row for the reason, then index the profile again.
        </>
      )}
    </>
  );
}

export default function StatusBanner({ profile, job, clones, cloning, starting, onIndex, onAdd }: {
  profile: WorkspaceProfile;
  /** The index job followed for this profile, live or just ended. */
  job: JobView | null;
  /** Clones started here with "Clone all pending". */
  clones: CloneProgress | null;
  /** Clones of the profile are in progress: the index action waits for them. */
  cloning: boolean;
  starting: boolean;
  onIndex: (o: IndexOptions) => void;
  onAdd: () => void;
}) {
  const banner = profileBanner(profile);
  const repos = profile.repos ?? [];
  const beingCloned = repos.filter((r) => r.checkout === 'cloning').length;
  const gone = repos.filter((r) => r.checkout === 'unavailable').length;
  const failedClones = repos.filter(cloneFailed).length;
  const attention = repos.filter(hasLifecycleAttention).length;
  const step = banner.kind === 'indexing' && job?.id === banner.run.job_id ? job?.step : null;
  const canIndex = (banner.kind === 'needs_indexing' || banner.kind === 'indexed') && !cloning;
  const endedJob = job && !isJobLive(job.status) && job.status !== 'done' && banner.kind !== 'indexing'
    ? job : null;
  const attentionJob = endedJob?.status === 'attention' ? endedJob : null;
  const failedJob = attentionJob ? null : endedJob;
  // Indexed, and something needs a look: never the colour of a clean success.
  const look = banner.kind === 'indexed' && (attention > 0 || attentionJob)
    ? LOOK.needs_indexing : LOOK[banner.kind];

  return (
    <div
      data-testid="profile-banner"
      data-state={banner.kind}
      role="status"
      className={`flex flex-wrap items-start gap-x-4 gap-y-3 rounded-xl border px-4 py-3 text-sm ${look}`}
    >
      <div className="flex-1 min-w-[14rem] space-y-1">
        {banner.kind === 'empty' && (
          <p data-testid="repos-empty-state">
            <strong>This profile has no repositories of its own.</strong> Add them, then index the profile.
          </p>
        )}
        {banner.kind === 'needs_indexing' && <p>{needsIndexingText(banner)}</p>}
        {banner.kind === 'indexed' && (
          <p>
            <strong>Indexed.</strong> {repoCount(banner.total)}, last indexed{' '}
            <Time iso={banner.lastIndexedAt} />
            {banner.modules && `, ${banner.modules.present} modules present, ${banner.modules.excluded} excluded`}.
          </p>
        )}
        {banner.kind === 'indexing' && (
          <>
            <p>
              <strong>Indexing</strong> by{' '}
              {banner.run.job_id !== null
                ? <JobLink id={banner.run.job_id}>{runText(banner.run)}</JobLink>
                : runText(banner.run)}
              {banner.run.started_at && <>, started <Time iso={banner.run.started_at} /></>}.
            </p>
            {step && <p data-testid="banner-job-step" aria-live="off" className="font-mono text-xs break-words">{step}</p>}
            {banner.uncovered > 0 && (
              <p data-testid="banner-uncovered">
                {repoCount(banner.uncovered)} added after this run started: index the profile again when it ends.
              </p>
            )}
          </>
        )}
        {failedJob && (
          <p data-testid="banner-job-failed" className="text-red-800 break-words">
            <JobLink id={failedJob.id}>Job #{failedJob.id}</JobLink> ended as {failedJob.status}
            {failedJob.error ? `: ${failedJob.error}` : '.'}
          </p>
        )}
        {attentionJob && (
          <div data-testid="banner-job-attention">
            <p>
              <JobLink id={attentionJob.id}>Job #{attentionJob.id}</JobLink> finished, but something
              needs attention{attentionJob.error ? ':' : '.'}
            </p>
            {attentionJob.error && (
              <p className="mt-1 whitespace-pre-wrap break-words text-xs">{attentionJob.error}</p>
            )}
          </div>
        )}
        {clones && clones.total > 0 && (
          <p data-testid={`clone-all-status-${profile.id}`}>
            Cloned {clones.cloned} of {repoCount(clones.total)}
            {clones.running > 0 && `, ${clones.running} in progress`}
            {clones.failed > 0 && `, ${clones.failed} failed: open the row for the reason`}.
          </p>
        )}
        {cloning && (
          <p data-testid="banner-cloning">
            {!clones && `${repoCount(beingCloned)} being cloned. `}
            The profile can be indexed when the clones have finished.
          </p>
        )}
        {canIndex && repos.some((r) => r.checkout === 'missing') && (
          <p data-testid="banner-index-clones">Indexing first clones the repositories that are not cloned yet.</p>
        )}
        {!clones && failedClones > 0 && (
          <p>The clone of {repoCount(failedClones)} failed: open the row for the reason.</p>
        )}
        {gone > 0 && (
          <p data-testid="banner-checkout-gone">
            The files of {repoCount(gone)} are no longer on the server: open the row for what to do.
          </p>
        )}
        {attention > 0 && (
          <p data-testid="banner-attention">
            The last run left a note on {repoCount(attention)}: open the row, or see{' '}
            <a href="/admin/lifecycle" className={LINK}>Module Lifecycle</a>.
          </p>
        )}
      </div>
      {banner.kind === 'empty' && (
        <button type="button" onClick={onAdd} className={BTN_PRIMARY} data-testid="add-repos-button">Add repositories</button>
      )}
      {canIndex && (
        <IndexButton key={profile.id} starting={starting} onIndex={onIndex} />
      )}
    </div>
  );
}
