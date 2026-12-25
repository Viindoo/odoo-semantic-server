// SPDX-License-Identifier: AGPL-3.0-or-later
// Dialogs that change a profile or a repository, and the confirmations.
import { useState, type ReactNode } from 'react';
import { submitJson, type SubmitResult } from '../../lib/apiClient';
import {
  childrenOf,
  inheritedFrom,
  newestVersionFirst,
  parentChoices,
  repoCount,
  repoShortName,
  type WorkspaceProfile,
  type WorkspaceRepo,
} from '../../lib/profileWorkspace';
import { visibilityLabel, type TenantNames } from '../../lib/profileVisibility';
import { DEFAULT_INDEX_OPTIONS, IndexOptionFields, indexBody, type IndexOptions } from './StatusBanner';
import { BTN, BTN_DANGER, BTN_PRIMARY, Dialog, Field, INPUT, LINK } from './ui';

const OTHER = '__other__';
const SHARED = '__shared__';

/** One request at a time; the dialog closes on success and shows an error otherwise. */
function useSubmit(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(request: () => Promise<SubmitResult<unknown>>, after?: (data: any) => Promise<void> | void) {
    setBusy(true);
    setError(null);
    const r = await request();
    if (r.ok) await after?.(r.data);
    setBusy(false);
    if (r.ok) onDone();
    else setError(r.error);
  }
  return { busy, error, setError, submit };
}

function Buttons({ onClose, busy, label, testid, danger = false, disabled = false }: {
  onClose: () => void; busy: boolean; label: string; testid: string; danger?: boolean; disabled?: boolean;
}) {
  return (
    <>
      <button type="button" onClick={onClose} disabled={busy} className={BTN}>Cancel</button>
      <button type="submit" disabled={busy || disabled} className={danger ? BTN_DANGER : BTN_PRIMARY} data-testid={testid}>
        {busy ? 'Working...' : label}
      </button>
    </>
  );
}

function VersionField({ versions, value, other, onChange, onOther, lockedHint }: {
  versions: string[];
  value: string;
  other: string;
  onChange: (v: string) => void;
  onOther: (v: string) => void;
  /** Set when the version follows the parent profile. */
  lockedHint: string | null;
}) {
  const options = [...new Set([...versions, ...(value && value !== OTHER ? [value] : [])])].sort(newestVersionFirst);
  return (
    <Field label="Odoo version" hint={lockedHint}>
      {(id) => (
        <>
          <select id={id} value={value} disabled={lockedHint !== null} onChange={(e) => onChange(e.target.value)} className={INPUT} data-testid="profile-version-input">
            {options.map((v) => <option key={v} value={v}>{v}</option>)}
            <option value={OTHER}>Other (new series)...</option>
          </select>
          {value === OTHER && (
            <input type="text" required value={other} onChange={(e) => onOther(e.target.value)} placeholder="e.g. 21.0" aria-label="New Odoo version" className={`${INPUT} mt-2`} data-testid="profile-version-other-input" />
          )}
        </>
      )}
    </Field>
  );
}

function NameField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Field label="Name" hint="1-50 letters, digits or underscores.">
      {(id) => (
        <input id={id} type="text" required pattern="[a-zA-Z0-9_]{1,50}" title="1-50 letters, digits or underscores" value={value} onChange={(e) => onChange(e.target.value)} className={INPUT} data-testid="profile-name-input" />
      )}
    </Field>
  );
}

function DescriptionField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Field label="Description">
      {(id) => <input id={id} type="text" value={value} onChange={(e) => onChange(e.target.value)} className={INPUT} data-testid="profile-description-input" />}
    </Field>
  );
}

export function CreateProfileDialog({ profiles, versions, tenants, tenantNames, onClose, onCreated }: {
  profiles: WorkspaceProfile[];
  versions: string[];
  tenants: { id: number; name: string }[];
  tenantNames: TenantNames;
  onClose: () => void;
  onCreated: (name: string) => Promise<void>;
}) {
  const [parentId, setParentId] = useState('');
  const [version, setVersion] = useState(versions[0] ?? OTHER);
  const [other, setOther] = useState('');
  const [owner, setOwner] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const { busy, error, setError, submit } = useSubmit(onClose);

  const parent = profiles.find((p) => String(p.id) === parentId) ?? null;
  const inheritedTenant = parent?.tenant_id ?? null;
  const ordered = [...profiles].sort((a, b) => newestVersionFirst(a.odoo_version, b.odoo_version)
    || a.name.localeCompare(b.name));

  function create() {
    const body: Record<string, unknown> = {
      name: name.trim(),
      version: parent ? parent.odoo_version : version === OTHER ? other.trim() : version,
      description: description.trim(),
      parent_id: parent?.id ?? null,
    };
    // Under a private parent the server gives the profile the parent's tenant.
    if (inheritedTenant === null) {
      if (owner === '') {
        setError('Choose the owner tenant, or Shared for an Odoo CE/EE base profile.');
        return;
      }
      if (owner === SHARED) {
        if (!confirm(
          'Create a SHARED profile? Every API key, including free-tier keys, will be able '
          + 'to read its modules and repos. Only Odoo CE/EE base profiles should be shared.',
        )) return;
        body.shared = true;
      } else {
        body.tenant_id = Number(owner);
      }
    }
    void submit(
      () => submitJson('/api/repos/profiles', { method: 'POST', body, fallback: 'Failed to create the profile.' }),
      () => onCreated(name.trim()),
    );
  }

  return (
    <Dialog
      title="New profile"
      testid="add-profile-form"
      busy={busy}
      error={error}
      onClose={onClose}
      onSubmit={create}
      footer={<Buttons onClose={onClose} busy={busy} label="Create profile" testid="add-profile-button" />}
    >
      <p className="text-xs text-gray-600">
        Pick the parent first: a child inherits its parent's Odoo version, and a child of a private
        profile inherits its tenant. A profile is never more visible than its parent.
      </p>
      <Field label="Parent profile">
        {(id) => (
          <select id={id} value={parentId} onChange={(e) => setParentId(e.target.value)} className={INPUT} data-testid="profile-parent-input">
            <option value="">- none (root profile) -</option>
            {ordered.map((p) => (
              <option key={p.id} value={String(p.id)}>{p.name} ({p.odoo_version}, {visibilityLabel(p, tenantNames)})</option>
            ))}
          </select>
        )}
      </Field>
      <VersionField
        versions={versions}
        value={parent ? parent.odoo_version : version}
        other={other}
        onChange={setVersion}
        onOther={setOther}
        lockedHint={parent ? 'Inherited from the parent profile.' : null}
      />
      <Field
        label="Owner (tenant)"
        hint={inheritedTenant !== null ? 'Inherited from the private parent profile.' : null}
      >
        {(id) => (
          <select
            id={id}
            value={inheritedTenant !== null ? String(inheritedTenant) : owner}
            disabled={inheritedTenant !== null}
            onChange={(e) => setOwner(e.target.value)}
            className={INPUT}
            data-testid="profile-tenant-input"
          >
            <option value="">- choose the owner -</option>
            {tenants.map((t) => <option key={t.id} value={String(t.id)}>{t.name}</option>)}
            {inheritedTenant !== null && !tenants.some((t) => t.id === inheritedTenant) && (
              <option value={String(inheritedTenant)}>tenant {inheritedTenant}</option>
            )}
            <option value={SHARED}>Shared - every API key can read it (Odoo CE/EE base only)</option>
          </select>
        )}
      </Field>
      <NameField value={name} onChange={setName} />
      <DescriptionField value={description} onChange={setDescription} />
    </Dialog>
  );
}

export function EditProfileDialog({ profile, parent, versions, tenantNames, onClose, onSaved }: {
  profile: WorkspaceProfile;
  parent: WorkspaceProfile | null;
  versions: string[];
  tenantNames: TenantNames;
  onClose: () => void;
  onSaved: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState(profile.name);
  const [version, setVersion] = useState(profile.odoo_version);
  const [other, setOther] = useState('');
  const [description, setDescription] = useState(profile.description ?? '');
  const { busy, error, submit } = useSubmit(onClose);

  function save() {
    const body = {
      name: name.trim(),
      version: version === OTHER ? other.trim() : version,
      description: description.trim(),
    };
    void submit(
      () => submitJson(`/api/repos/profiles/${profile.id}`, {
        method: 'PATCH', body, fallback: 'Failed to update the profile.',
      }),
      () => onSaved(body.name),
    );
  }

  return (
    <Dialog
      title={`Edit ${profile.name}`}
      testid={`edit-profile-form-${profile.id}`}
      busy={busy}
      error={error}
      onClose={onClose}
      onSubmit={save}
      footer={<Buttons onClose={onClose} busy={busy} label="Save" testid="edit-profile-save" />}
    >
      <NameField value={name} onChange={setName} />
      <VersionField
        versions={versions}
        value={version}
        other={other}
        onChange={setVersion}
        onOther={setOther}
        lockedHint={parent ? `Inherited from the parent profile ${parent.name}.` : null}
      />
      <DescriptionField value={description} onChange={setDescription} />
      <p className="text-xs text-gray-600">
        Owner: {visibilityLabel(profile, tenantNames)}. Change it on the{' '}
        <a href="/admin/tenants" className={LINK}>Tenants page</a> (its repositories follow).
      </p>
    </Dialog>
  );
}

export function ChangeParentDialog({ profile, profiles, onClose, onChanged }: {
  profile: WorkspaceProfile;
  profiles: WorkspaceProfile[];
  onClose: () => void;
  onChanged: () => Promise<void>;
}) {
  const current = profile.parent_profile_id == null ? '' : String(profile.parent_profile_id);
  const [parentId, setParentId] = useState(current);
  const { busy, error, submit } = useSubmit(onClose);
  const choices = parentChoices(profile, profiles);

  const chosen = parentId ? Number(parentId) : null;
  const inherited = inheritedFrom({ ...profile, parent_profile_id: chosen }, profiles);
  const total = inherited.reduce((n, x) => n + x.count, 0);

  return (
    <Dialog
      title={`Change the parent of ${profile.name}`}
      testid="change-parent-dialog"
      busy={busy}
      error={error}
      onClose={onClose}
      onSubmit={() => void submit(
        () => submitJson(`/api/repos/profiles/${profile.id}/parent`, {
          method: 'PATCH', body: { parent_id: chosen }, fallback: 'Failed to change the parent.',
        }),
        onChanged,
      )}
      footer={<Buttons onClose={onClose} busy={busy} disabled={parentId === current} label="Change parent" testid="change-parent-confirm" />}
    >
      <Field label="Parent profile" hint={`Only Odoo ${profile.odoo_version} profiles that are not below ${profile.name} can be its parent.`}>
        {(id) => (
          <select id={id} value={parentId} onChange={(e) => setParentId(e.target.value)} className={INPUT} data-testid="profile-parent-select">
            <option value="">- none (root profile) -</option>
            {choices.map((p) => <option key={p.id} value={String(p.id)}>{p.name}</option>)}
          </select>
        )}
      </Field>
      {parentId !== current && (
        <p data-testid="change-parent-effect" className="text-sm text-amber-900 bg-amber-50 border border-amber-300 rounded-lg px-3 py-2">
          Queries on {profile.name} and on the profiles below it will use{' '}
          {total === 0
            ? 'no inherited repository.'
            : `${repoCount(total)} inherited from ${inherited.map((x) => x.profile.name).join(', ')}.`}
        </p>
      )}
    </Dialog>
  );
}

export function DeleteProfileDialog({ profile, profiles, onClose, onDeleted }: {
  profile: WorkspaceProfile;
  profiles: WorkspaceProfile[];
  onClose: () => void;
  onDeleted: () => Promise<void>;
}) {
  const { busy, error, submit } = useSubmit(onClose);
  const repos = profile.repos ?? [];
  const children = childrenOf(profile, profiles);

  if (children.length > 0) {
    return (
      <Dialog
        title={`${profile.name} has child profiles`}
        testid="delete-profile-dialog"
        onClose={onClose}
        footer={<button type="button" data-autofocus onClick={onClose} className={BTN_PRIMARY}>Close</button>}
      >
        <p className="text-sm text-gray-700">
          A profile can be deleted once no other profile inherits from it. Change the parent of these
          profiles, or delete them, first:
        </p>
        <ul className="list-disc pl-5 text-sm text-gray-900" data-testid="delete-profile-children">
          {children.map((c) => <li key={c.id}>{c.name}</li>)}
        </ul>
      </Dialog>
    );
  }

  return (
    <Dialog
      title={`Delete ${profile.name}?`}
      testid="delete-profile-dialog"
      busy={busy}
      error={error}
      onClose={onClose}
      onSubmit={() => void submit(
        () => submitJson(`/api/repos/profiles/${profile.id}`, { method: 'DELETE', body: {} }),
        onDeleted,
      )}
      footer={<Buttons onClose={onClose} busy={busy} danger label="Delete profile" testid="delete-profile-confirm" />}
    >
      <p className="text-sm text-gray-700">
        This removes the profile{repos.length > 0 && <> and its {repoCount(repos.length)}</>}. Modules that no
        other repository provides leave the index. This cannot be undone.
      </p>
      {repos.length > 0 && (
        <ul className="list-disc pl-5 text-sm font-mono text-gray-900 max-h-48 overflow-y-auto">
          {repos.map((r) => <li key={r.id}>{repoShortName(r.url)} ({r.branch})</li>)}
        </ul>
      )}
    </Dialog>
  );
}

/** A confirmation whose button sends one request. */
export function ConfirmDialog({ title, testid, label, danger = false, request, onClose, onDone, children }: {
  title: string;
  testid: string;
  label: string;
  danger?: boolean;
  request: () => Promise<SubmitResult<unknown>>;
  onClose: () => void;
  onDone: (data: any) => Promise<void>;
  children: ReactNode;
}) {
  const { busy, error, submit } = useSubmit(onClose);
  return (
    <Dialog
      title={title}
      testid={testid}
      busy={busy}
      error={error}
      onClose={onClose}
      onSubmit={() => void submit(request, onDone)}
      footer={<Buttons onClose={onClose} busy={busy} danger={danger} label={label} testid={`${testid}-confirm`} />}
    >
      <div className="text-sm text-gray-700">{children}</div>
    </Dialog>
  );
}

export function EditRepoDialog({ repo, sshKeys, onClose, onSaved }: {
  repo: WorkspaceRepo;
  sshKeys: { id: number; name: string }[];
  onClose: () => void;
  onSaved: (fields: string[]) => Promise<void>;
}) {
  const currentKey = repo.ssh_key_id == null ? '' : String(repo.ssh_key_id);
  const [url, setUrl] = useState(repo.url);
  const [branch, setBranch] = useState(repo.branch);
  const [keyId, setKeyId] = useState(currentKey);
  const { busy, error, submit } = useSubmit(onClose);

  function save() {
    const body: Record<string, unknown> = {};
    if (url.trim() !== repo.url) body.url = url.trim();
    if (branch.trim() !== repo.branch) body.branch = branch.trim();
    if (keyId !== currentKey) {
      if (keyId === '') body.clear_ssh_key = true;
      else body.ssh_key_id = Number(keyId);
    }
    if (Object.keys(body).length === 0) {
      onClose();
      return;
    }
    void submit(
      () => submitJson(`/api/repos/repos/${repo.id}`, { method: 'PATCH', body }),
      (data: { updated_fields?: string[] }) => onSaved(data.updated_fields ?? []),
    );
  }

  return (
    <Dialog
      title={`Edit ${repoShortName(repo.url)}`}
      testid={`edit-repo-form-${repo.id}`}
      busy={busy}
      error={error}
      onClose={onClose}
      onSubmit={save}
      footer={<Buttons onClose={onClose} busy={busy} label="Save changes" testid={`edit-repo-submit-${repo.id}`} />}
    >
      <Field label="URL">
        {(id) => <input id={id} type="text" required value={url} onChange={(e) => setUrl(e.target.value)} className={`${INPUT} font-mono`} data-testid={`edit-repo-url-${repo.id}`} />}
      </Field>
      <Field label="Branch">
        {(id) => <input id={id} type="text" required value={branch} onChange={(e) => setBranch(e.target.value)} className={INPUT} data-testid={`edit-repo-branch-${repo.id}`} />}
      </Field>
      <Field label="SSH key" hint="Required for git@ and ssh:// URLs.">
        {(id) => (
          <select id={id} value={keyId} onChange={(e) => setKeyId(e.target.value)} className={INPUT} data-testid={`edit-repo-ssh-key-${repo.id}`}>
            <option value="">- none -</option>
            {currentKey && !sshKeys.some((k) => String(k.id) === currentKey) && <option value={currentKey}>key {currentKey}</option>}
            {sshKeys.map((k) => <option key={k.id} value={String(k.id)}>{k.name}</option>)}
          </select>
        )}
      </Field>
    </Dialog>
  );
}

export function IndexAllDialog({ profileCount, start, onClose, onStarted }: {
  profileCount: number;
  start: (body: Record<string, string>) => Promise<SubmitResult<unknown>>;
  onClose: () => void;
  onStarted: (jobId: number) => Promise<void>;
}) {
  const [options, setOptions] = useState<IndexOptions>(DEFAULT_INDEX_OPTIONS);
  const [profileWorkers, setProfileWorkers] = useState('1');
  const { busy, error, submit } = useSubmit(onClose);
  return (
    <Dialog
      title="Index all profiles"
      testid="index-all-dialog"
      busy={busy}
      error={error}
      onClose={onClose}
      onSubmit={() => void submit(
        () => start({ ...indexBody(options), profile_workers: profileWorkers || '1' }),
        (data: { job_id: number }) => onStarted(data.job_id),
      )}
      footer={<Buttons onClose={onClose} busy={busy} label="Start indexing" testid="index-all-start" />}
    >
      <p className="text-sm text-gray-700">
        One job indexes every repository of all {profileCount} profiles. It can take hours.
      </p>
      <label className="flex items-center gap-2 text-sm text-gray-700">
        <input
          type="number" min={1} max={4} required value={profileWorkers}
          onChange={(e) => setProfileWorkers(e.target.value)}
          data-testid="index-all-profile-workers"
          className="w-16 border border-gray-300 rounded-lg px-2 py-1 text-sm text-center"
        />
        <span>profiles at the same time (1-4)</span>
      </label>
      <IndexOptionFields value={options} onChange={setOptions} prefix="index-all" />
    </Dialog>
  );
}
