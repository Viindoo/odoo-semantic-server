// SPDX-License-Identifier: AGPL-3.0-or-later
// The repositories of the selected profile: one row each, details on demand.
import { Fragment, useEffect, useState } from 'react';
import { submitJson } from '../../lib/apiClient';
import { repoIndexState, type IndexStateKind } from '../../lib/jobs';
import {
  cloneFailed,
  indexedButEmpty,
  hasLifecycleAttention,
  repoModules,
  repoShortName,
  type Checkout,
  type WorkspaceRepo,
} from '../../lib/profileWorkspace';
import { ActionMenu, Badge, LINK, Wrapping, type Tone } from './ui';
import Time from '../Time';

const CLONE: Record<Checkout | 'failed', { text: string; tone: Tone }> = {
  present: { text: 'cloned', tone: 'ok' },
  missing: { text: 'not cloned', tone: 'mute' },
  cloning: { text: 'cloning', tone: 'info' },
  unavailable: { text: 'files gone', tone: 'warn' },
  failed: { text: 'clone failed', tone: 'error' },
};

const INDEX_TONE: Record<IndexStateKind, Tone> = {
  indexing: 'info', indexed: 'ok', failed: 'error', not_indexed: 'mute',
};

function CloneLog({ repoId, checkout, reason }: {
  repoId: number; checkout: Checkout; reason: string | null;
}) {
  const [log, setLog] = useState<{ path: string | null; text: string } | null>(null);
  useEffect(() => {
    let current = true;
    void submitJson<{ log?: { path: string; tail: string | null; truncated: boolean } | null }>(
      `/api/repos/repos/${repoId}/clone-status`, { method: 'GET', stepUp: false },
    ).then((r) => {
      if (!current) return;
      const found = r.ok ? r.data.log : null;
      if (!r.ok) setLog({ path: null, text: r.error ?? 'Could not read the clone log.' });
      else if (!found) setLog({ path: null, text: 'No clone log for this repository.' });
      else if (found.tail === null) {
        setLog({ path: found.path, text: 'No clone log for this repository.' });
      } else {
        setLog({
          path: found.path,
          text: (found.truncated ? '[showing the end of the log]\n' : '') + (found.tail || '(empty)'),
        });
      }
    });
    return () => { current = false; };
    // Read again when the clone moves on, or ends with another reason.
  }, [repoId, checkout, reason]);

  return (
    <div data-testid={`repo-clone-log-${repoId}`}>
      <p className="text-xs font-medium text-gray-600">
        Clone log{log?.path && <span className="font-mono font-normal"> <Wrapping text={log.path} /></span>}
      </p>
      <pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-xs bg-gray-900 text-gray-100 rounded-lg p-3">
        {log ? log.text : 'Loading...'}
      </pre>
    </div>
  );
}

function RepoDetail({ repo, keyName, showLog, onToggleLog }: {
  repo: WorkspaceRepo; keyName: string | null; showLog: boolean; onToggleLog: () => void;
}) {
  const state = repoIndexState(repo);
  const c = repo.lifecycle_counts;
  return (
    // Takes the table's width without widening its columns.
    <div data-testid={`repo-detail-${repo.id}`} className="w-0 min-w-full space-y-3 text-sm">
      <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1 text-xs">
        <dt className="text-gray-500">URL</dt>
        <dd className="font-mono break-words text-gray-800"><Wrapping text={repo.url} /></dd>
        <dt className="text-gray-500">SSH key</dt>
        <dd className="text-gray-800">{keyName ?? 'none'}</dd>
        <dt className="text-gray-500">Path on the server</dt>
        <dd className="font-mono break-words text-gray-800" data-testid={`repo-local-path-${repo.id}`}><Wrapping text={repo.local_path || '-'} /></dd>
        <dt className="text-gray-500">Indexed commit</dt>
        <dd className="font-mono break-all text-gray-800">{repo.head_sha || '-'}</dd>
        {c && repoModules(repo) && (
          <>
            <dt className="text-gray-500">Modules</dt>
            <dd className="text-gray-800">
              {c.present} present, {c.excluded} excluded (not installable, license or unreadable manifest), {c.retired} retired
            </dd>
          </>
        )}
      </dl>
      {repo.checkout === 'unavailable' && (
        <p data-testid={`repo-checkout-gone-${repo.id}`} className="text-xs text-amber-900 bg-amber-50 rounded-lg p-3">
          The directory above is missing and is not cloned again automatically, because it may be on a
          disk that is not mounted. Bring the directory back, or remove the repository and add it again.
        </p>
      )}
      {cloneFailed(repo) && repo.clone_error_msg && (
        <div>
          <p className="text-xs font-medium text-red-700">Clone error</p>
          <pre className="mt-1 whitespace-pre-wrap break-words text-xs text-red-800 bg-red-50 rounded-lg p-3">{repo.clone_error_msg}</pre>
        </div>
      )}
      {state.kind === 'failed' && (
        <div data-testid={`repo-index-error-${repo.id}`}>
          <p className="text-xs font-medium text-red-700">Last index run failed</p>
          <pre className="mt-1 whitespace-pre-wrap break-words text-xs text-red-800 bg-red-50 rounded-lg p-3">{state.error}</pre>
        </div>
      )}
      {hasLifecycleAttention(repo) && (
        <div data-testid={`repo-attention-${repo.id}`}>
          <p className="text-xs font-medium text-amber-800">Note from the last run <Time iso={repo.lifecycle_attention_at} /></p>
          <p className="mt-1 whitespace-pre-wrap break-words text-xs text-amber-900 bg-amber-50 rounded-lg p-3">
            {repo.lifecycle_attention ?? 'The run recorded that this repository needs a look.'}
          </p>
        </div>
      )}
      {showLog
        ? <CloneLog repoId={repo.id} checkout={repo.checkout} reason={repo.clone_error_msg ?? null} />
        : <button type="button" onClick={onToggleLog} className={`text-xs ${LINK}`} data-testid={`repo-clone-log-open-${repo.id}`}>Show clone log</button>}
    </div>
  );
}

export default function RepoTable({ repos, sshKeyNames, onEdit, onResetEmbed, onDelete }: {
  repos: WorkspaceRepo[];
  sshKeyNames: Record<number, string>;
  onEdit: (r: WorkspaceRepo) => void;
  onResetEmbed: (r: WorkspaceRepo) => void;
  onDelete: (r: WorkspaceRepo) => void;
}) {
  /** Open rows, and whether their clone log is shown. */
  const [open, setOpen] = useState<Record<number, { log: boolean }>>({});

  function toggle(id: number) {
    setOpen(({ [id]: was, ...rest }) => (was ? rest : { ...rest, [id]: { log: false } }));
  }
  const showLog = (id: number) => setOpen((o) => ({ ...o, [id]: { log: true } }));

  return (
    // relative: keeps the screen-reader-only text inside the scroll area.
    <div className="relative overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-gray-500 text-xs uppercase tracking-wide text-left border-b border-gray-200">
          <tr>
            <th scope="col" className="py-2 pr-2 font-medium">Repository</th>
            <th scope="col" className="py-2 px-2 font-medium">Branch</th>
            <th scope="col" className="py-2 px-2 font-medium">Clone</th>
            <th scope="col" className="py-2 px-2 font-medium">Index</th>
            <th scope="col" className="py-2 px-2 font-medium" title="Modules queries can use, of all modules found in the repository">Modules</th>
            <th scope="col" className="py-2 px-2 font-medium">Last indexed</th>
            <th scope="col" className="py-2 pl-2"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {repos.map((repo) => {
            const state = repoIndexState(repo);
            const cloneState = cloneFailed(repo) ? 'failed' : repo.checkout;
            const modules = repoModules(repo);
            const empty = indexedButEmpty(repo);
            const detail = open[repo.id];
            const name = repoShortName(repo.url);
            return (
              <Fragment key={repo.id}>
                <tr data-testid="repo-row" data-repo-id={repo.id} className="border-b border-gray-100 hover:bg-gray-50 align-top">
                  <td className="py-2.5 pr-2">
                    <button
                      type="button"
                      onClick={() => toggle(repo.id)}
                      aria-expanded={Boolean(detail)}
                      title={repo.url}
                      data-testid={`repo-toggle-${repo.id}`}
                      className="flex items-start gap-1.5 text-left font-mono text-xs leading-5 text-gray-900 hover:text-viindoo-primary-text rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-viindoo-primary-deep"
                    >
                      <span aria-hidden="true" className={`text-gray-400 transition-transform ${detail ? 'rotate-90' : ''}`}>&#9656;</span>
                      <span><Wrapping text={name} /></span>
                    </button>
                  </td>
                  <td className="py-2.5 px-2 text-gray-700 break-all">{repo.branch}</td>
                  <td className="py-2.5 px-2 whitespace-nowrap" data-testid={`repo-clone-status-${repo.id}`} data-state={cloneState}>
                    <Badge tone={CLONE[cloneState].tone} title={cloneState === 'failed' ? repo.clone_error_msg ?? undefined : undefined}>
                      {CLONE[cloneState].text}
                    </Badge>
                  </td>
                  <td className="py-2.5 px-2" data-testid={`repo-index-status-${repo.id}`} data-state={state.kind} data-empty={empty}>
                    <Badge tone={empty ? 'warn' : INDEX_TONE[state.kind]} title={state.error ?? undefined}>
                      {empty ? 'indexed - nothing usable' : state.label.toLowerCase()}
                    </Badge>
                    {hasLifecycleAttention(repo) && (
                      <span className="ml-1"><Badge tone="warn" title={repo.lifecycle_attention ?? undefined}>note</Badge></span>
                    )}
                    {state.note && (
                      <p className="mt-1 text-xs text-amber-800" data-testid={`repo-index-note-${repo.id}`}>{state.note}</p>
                    )}
                  </td>
                  <td className="py-2.5 px-2 whitespace-nowrap text-gray-900" data-testid={`repo-modules-${repo.id}`}>
                    {modules ? <>{modules.present} <span className="text-gray-500 text-xs">/ {modules.total}</span></> : '-'}
                  </td>
                  <td className="py-2.5 px-2 text-gray-600 text-xs leading-5"><Time iso={state.lastIndexedAt} short /></td>
                  <td className="py-1.5 pl-2 text-right">
                    <ActionMenu
                      label={`Actions for ${name}`}
                      testid={`repo-menu-${repo.id}`}
                      items={[
                        { label: 'Edit URL, branch or key', testid: `edit-repo-button-${repo.id}`, onSelect: () => onEdit(repo) },
                        { label: 'Clone log', testid: `repo-clone-log-button-${repo.id}`, onSelect: () => showLog(repo.id) },
                        // Only an indexed repository has embeddings to rebuild.
                        ...(repo.head_sha ? [{
                          label: 'Re-embed', testid: `reset-embed-button-${repo.id}`, onSelect: () => onResetEmbed(repo),
                        }] : []),
                        { label: 'Remove', testid: `delete-repo-button-${repo.id}`, danger: true, onSelect: () => onDelete(repo) },
                      ]}
                    />
                  </td>
                </tr>
                {detail && (
                  <tr className="border-b border-gray-100 bg-gray-50">
                    <td colSpan={7} className="px-4 py-3">
                      <RepoDetail
                        repo={repo}
                        keyName={repo.ssh_key_id ? sshKeyNames[repo.ssh_key_id] ?? `key ${repo.ssh_key_id}` : null}
                        showLog={detail.log}
                        onToggleLog={() => showLog(repo.id)}
                      />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
