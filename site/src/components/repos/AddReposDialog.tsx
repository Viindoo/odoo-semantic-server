// SPDX-License-Identifier: AGPL-3.0-or-later
// Add several repositories to the selected profile in one request.
import { useState } from 'react';
import { submitJson } from '../../lib/apiClient';
import {
  PREVIEW_TEXT,
  addBlocker,
  copySources,
  parseRepoUrls,
  previewRows,
  suggestedSource,
} from '../../lib/addRepos';
import { repoCount, type WorkspaceProfile } from '../../lib/profileWorkspace';
import { BTN, BTN_PRIMARY, Badge, Dialog, Field, INPUT, Wrapping, type Tone } from './ui';

export interface AddResult {
  url: string;
  branch: string;
  status: 'added' | 'duplicate' | 'invalid' | 'error';
  repo_id: number | null;
  clone_status: string | null;
  error: string | null;
}

interface AddResponse {
  added: number;
  skipped: number;
  results: AddResult[];
}

const OUTCOME: Record<AddResult['status'], { text: string; tone: Tone }> = {
  added: { text: 'added', tone: 'ok' },
  duplicate: { text: 'already in this profile', tone: 'mute' },
  invalid: { text: 'not accepted', tone: 'error' },
  error: { text: 'failed', tone: 'error' },
};

const TH = 'py-1.5 px-2 text-left text-xs font-medium text-gray-500';

export default function AddReposDialog({ profile, profiles, sshKeys, cloning, onClose, onAdded }: {
  profile: WorkspaceProfile;
  profiles: WorkspaceProfile[];
  sshKeys: { id: number; name: string }[];
  /** Clones of the profile are in progress: no index run can start now. */
  cloning: boolean;
  onClose: () => void;
  /** The server answered; `index`: the user also asked for an index run. */
  onAdded: (outcome: { added: number; refused: number; index: boolean }) => Promise<void>;
}) {
  const sources = copySources(profile, profiles);
  const [mode, setMode] = useState<'copy' | 'paste'>(sources.length > 0 ? 'copy' : 'paste');
  const [sourceId, setSourceId] = useState(() => String(suggestedSource(profile, sources)?.id ?? ''));
  const [text, setText] = useState('');
  const [branch, setBranch] = useState(profile.odoo_version);
  const [keyId, setKeyId] = useState(sshKeys.length === 1 ? String(sshKeys[0].id) : '');
  const [unchecked, setUnchecked] = useState<ReadonlySet<string>>(new Set());
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<AddResult[] | null>(null);

  const urls = mode === 'copy'
    ? (sources.find((p) => String(p.id) === sourceId)?.repos ?? []).map((r) => r.url)
    : parseRepoUrls(text);
  const rows = previewRows(urls, branch, profile.repos ?? [], unchecked);
  const chosen = rows.filter((r) => r.state === 'new' && !unchecked.has(r.url));
  const blocker = addBlocker(chosen, branch, keyId);

  function toggle(url: string) {
    setUnchecked((was) => {
      const next = new Set(was);
      if (!next.delete(url)) next.add(url);
      return next;
    });
  }

  async function send(index: boolean) {
    if (blocker) return;
    setSending(true);
    setError(null);
    const r = await submitJson<AddResponse>(`/api/repos/profiles/${profile.id}/repos`, {
      method: 'POST',
      body: {
        repos: chosen.map(({ url, branch: b }) => ({ url, branch: b })),
        branch: branch.trim(),
        ssh_key_id: keyId || null,
      },
    });
    if (!r.ok) {
      setSending(false);
      setError(r.error);
      return;
    }
    const answers = r.data.results;
    const added = answers.filter((x) => x.status === 'added').length;
    const refused = answers.length - added;
    // A refused row is shown at once, before the page itself catches up.
    if (refused > 0) setResults(answers);
    await onAdded({ added, refused, index });
    setSending(false);
    if (refused === 0) onClose();
  }

  if (results) {
    const added = results.filter((r) => r.status === 'added').length;
    return (
      <Dialog
        title={`${added} of ${repoCount(results.length)} added to ${profile.name}`}
        testid="add-repos-results"
        wide
        busy={sending}
        onClose={onClose}
        footer={<button type="button" data-autofocus disabled={sending} onClick={onClose} className={BTN_PRIMARY} data-testid="add-repos-results-close">Close</button>}
      >
        <table className="w-full text-sm">
          <thead className="border-b border-gray-200">
            <tr><th className={TH}>Repository</th><th className={TH}>Branch</th><th className={TH}>Result</th></tr>
          </thead>
          <tbody>
            {results.map((r, i) => (
              <tr key={i} data-testid="add-repos-result" data-status={r.status} className="border-b border-gray-100 align-top">
                <td className="py-2 px-2 font-mono text-xs"><Wrapping text={r.url} /></td>
                <td className="py-2 px-2">{r.branch}</td>
                <td className="py-2 px-2">
                  <Badge tone={OUTCOME[r.status].tone}>{OUTCOME[r.status].text}</Badge>
                  {r.error && <p className="mt-1 text-xs text-red-700 break-words">{r.error}</p>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Dialog>
    );
  }

  const n = chosen.length;
  return (
    <Dialog
      title={`Add repositories to ${profile.name}`}
      testid="add-repos-dialog"
      wide
      busy={sending}
      error={error}
      onClose={onClose}
      footer={
        <>
          {blocker && urls.length > 0 && (
            <p className="mr-auto self-center text-xs text-amber-800" data-testid="add-repos-blocker">{blocker}</p>
          )}
          <button type="button" onClick={onClose} disabled={sending} className={BTN} data-testid="add-repos-cancel">Cancel</button>
          <button type="button" onClick={() => void send(false)} disabled={sending || blocker !== null} className={BTN} data-testid="add-repos-submit">
            {sending ? 'Adding...' : `Add ${repoCount(n)}`}
          </button>
          <button type="button" onClick={() => void send(true)}
            disabled={sending || blocker !== null || cloning}
            title={cloning ? 'Repositories of this profile are being cloned: index it when they have finished.' : undefined}
            className={BTN_PRIMARY} data-testid="add-repos-submit-index">
            {`Add ${n} and index profile`}
          </button>
        </>
      }
    >
      <div className="inline-flex rounded-lg border border-gray-300 overflow-hidden" role="group" aria-label="Where the repositories come from">
        {([['copy', 'Copy from another profile'], ['paste', 'Paste URLs']] as const).map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={mode === id}
            disabled={id === 'copy' && sources.length === 0}
            onClick={() => setMode(id)}
            data-testid={`add-repos-mode-${id}`}
            className={`px-3 py-1.5 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-viindoo-primary-deep disabled:opacity-50 ${mode === id ? 'bg-viindoo-dark text-white' : 'bg-white text-gray-700 hover:bg-gray-50'}`}
          >{label}</button>
        ))}
      </div>

      {mode === 'copy' ? (
        <Field label="Copy repositories from">
          {(id) => (
            <select id={id} data-autofocus value={sourceId} onChange={(e) => { setSourceId(e.target.value); setUnchecked(new Set()); }} className={INPUT} data-testid="add-repos-source">
              <option value="">- choose a profile -</option>
              {sources.map((p) => (
                <option key={p.id} value={String(p.id)}>{p.name} ({repoCount(p.repos?.length ?? 0)})</option>
              ))}
            </select>
          )}
        </Field>
      ) : (
        <Field label="Repository URLs, one per line">
          {(id) => (
            <textarea
              id={id}
              data-autofocus
              rows={5}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={'git@github.com:your-org/your-repo.git\nhttps://github.com/your-org/your-repo.git'}
              className={`${INPUT} font-mono text-xs`}
              data-testid="repos-url-input"
            />
          )}
        </Field>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Branch" hint="The Odoo version of this profile, unless you change it.">
          {(id) => <input id={id} type="text" value={branch} onChange={(e) => setBranch(e.target.value)} className={INPUT} data-testid="repos-branch-input" />}
        </Field>
        <Field label="SSH key" hint="Used for git@ and ssh:// URLs only.">
          {(id) => (
            <select id={id} value={keyId} onChange={(e) => setKeyId(e.target.value)} className={INPUT} data-testid="repos-ssh-key-input">
              <option value="">{sshKeys.length === 0 ? '- no key on this server -' : '- choose a key -'}</option>
              {sshKeys.map((k) => <option key={k.id} value={String(k.id)}>{k.name}</option>)}
            </select>
          )}
        </Field>
      </div>

      {rows.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold text-gray-800">Preview ({n} selected)</h3>
          <table className="w-full text-sm mt-1">
            <thead className="border-b border-gray-200">
              <tr>
                <th className={TH}><span className="sr-only">Add</span></th>
                <th className={TH}>Repository</th><th className={TH}>Branch</th><th className={TH}>Check</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} data-testid="add-repos-preview-row" data-state={r.state} className="border-b border-gray-100 align-top">
                  <td className="py-1.5 px-2">
                    <input
                      type="checkbox"
                      aria-label={`Add ${r.url}`}
                      checked={r.state === 'new' && !unchecked.has(r.url)}
                      disabled={r.state !== 'new'}
                      onChange={() => toggle(r.url)}
                      className="w-4 h-4 rounded border-gray-300"
                    />
                  </td>
                  <td className={`py-1.5 px-2 font-mono text-xs ${r.state === 'new' ? 'text-gray-900' : 'text-gray-500'}`}><Wrapping text={r.url} /></td>
                  <td className="py-1.5 px-2">{r.branch}</td>
                  <td className="py-1.5 px-2">
                    <Badge tone={r.state === 'new' ? 'ok' : r.state === 'invalid' || r.state === 'name_taken' ? 'error' : 'mute'}>{PREVIEW_TEXT[r.state]}</Badge>
                    {r.reason && <p className="mt-1 text-xs text-gray-600 break-words"><Wrapping text={r.reason} /></p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Dialog>
  );
}
