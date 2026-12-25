// SPDX-License-Identifier: AGPL-3.0-or-later
// Profiles & Repositories React island: every profile on the left, the selected
// one on the right. Data is re-fetched in place after each change and while a
// clone or an index run is in progress; the page never reloads itself.
import { useCallback, useEffect, useState } from 'react';
import { submitJson, type SubmitResult } from '../../lib/apiClient';
import { flash } from '../../lib/flash';
import { isJobLive } from '../../lib/jobs';
import {
  ancestorsOf,
  cloneProgress,
  cloningBlocker,
  hasLiveWork,
  inheritedFrom,
  isProfileCloning,
  newestVersionFirst,
  profileBanner,
  profileNeedsAttention,
  repoCount,
  repoShortName,
  steadyCheckouts,
  plural,
  type ProfilesPayload,
  type StartedClones,
  type WorkspaceProfile,
  type WorkspaceRepo,
} from '../../lib/profileWorkspace';
import { privateAncestorOfShared, visibilityLabel, type TenantNames } from '../../lib/profileVisibility';
import AddReposDialog from '../../components/repos/AddReposDialog';
import ProfileList, { profileHref } from '../../components/repos/ProfileList';
import {
  ChangeParentDialog,
  ConfirmDialog,
  CreateProfileDialog,
  DeleteProfileDialog,
  EditProfileDialog,
  EditRepoDialog,
  IndexAllDialog,
} from '../../components/repos/ProfileDialogs';
import RepoTable from '../../components/repos/RepoTable';
import StatusBanner, { DEFAULT_INDEX_OPTIONS, indexBody, type IndexOptions } from '../../components/repos/StatusBanner';
import { useInFlight, useJob, usePolling } from '../../components/repos/useLive';
import { ActionMenu, BTN, BTN_PRIMARY, Badge, LINK, Wrapping } from '../../components/repos/ui';

/** A clone or index process reports itself a moment after the request that
 * started it, so the page keeps refreshing this long after one. */
const SETTLE_MS = 15000;

interface Props {
  initial: ProfilesPayload;
  sshKeys: { id: number; name: string }[];
  versions: string[];
  tenants: { id: number; name: string }[];
  /** `?profile=` of the request. */
  requested: string | null;
}

type OpenDialog =
  | { kind: 'create' | 'edit' | 'parent' | 'delete' | 'add-repos' | 'index-all' }
  | { kind: 'edit-repo' | 'delete-repo' | 'reset-embed'; repo: WorkspaceRepo };

function firstListed(profiles: WorkspaceProfile[]): string | null {
  const sorted = [...profiles].sort((a, b) => newestVersionFirst(a.odoo_version, b.odoo_version));
  return (sorted.find((p) => ancestorsOf(p, profiles).length === 0) ?? sorted[0])?.name ?? null;
}

/** Core symbols indexed for the profile's Odoo version; undefined until known. */
function useCoreSymbols(profile: WorkspaceProfile | null): number | undefined {
  const [byVersion, setByVersion] = useState<Record<string, number>>({});
  const version = profile?.odoo_version;
  const repoId = profile?.repos?.[0]?.id;
  const known = version !== undefined && version in byVersion;
  useEffect(() => {
    if (version === undefined || repoId === undefined || known) return;
    void submitJson<{ counts?: Record<string, number> }>(
      `/api/repos/repos/${repoId}/core-symbol-counts`, { method: 'GET', stepUp: false },
    ).then((r) => {
      // No count at all: the graph did not answer, so nothing is claimed.
      const count = r.ok ? r.data.counts?.[version] : undefined;
      if (count !== undefined) setByVersion((m) => ({ ...m, [version]: count }));
    });
  }, [version, repoId, known]);
  return version !== undefined && repoId !== undefined ? byVersion[version] : undefined;
}

export default function ReposIsland({ initial, sshKeys, versions, tenants, requested }: Props) {
  const [data, setData] = useState<ProfilesPayload>(initial);
  const [loadError, setLoadError] = useState<string | null>(initial.error ?? null);
  const [selectedName, setSelectedName] = useState(requested ?? firstListed(initial.profiles));
  const [dialog, setDialog] = useState<OpenDialog | null>(null);
  const [settling, setSettling] = useState(0);
  /** The latest index job started here, per profile id. */
  const [startedJobs, setStartedJobs] = useState<Record<number, number>>({});
  const [clones, setClones] = useState<StartedClones | null>(null);
  const { busy, run } = useInFlight();

  const profiles = data.profiles;
  const selected = profiles.find((p) => p.name === selectedName) ?? null;
  const tenantNames: TenantNames = Object.fromEntries(tenants.map((t) => [t.id, t.name]));
  const allVersions = [...new Set([...versions, ...profiles.map((p) => p.odoo_version)])].sort(newestVersionFirst);

  // --- Data -----------------------------------------------------------------

  const [requests] = useState(() => ({ last: 0 }));
  const refresh = useCallback(async () => {
    const mine = ++requests.last;
    const r = await submitJson<ProfilesPayload>('/api/repos/profiles', { method: 'GET', stepUp: false });
    if (mine !== requests.last) return; // a later request answers for this one
    const failure = (r.ok ? r.data.error : r.error) ?? null;
    setLoadError(failure);
    if (!failure) setData((was) => ({ ...r.data, profiles: steadyCheckouts(was.profiles, r.data.profiles) }));
  }, [requests]);

  /** After starting a process: refresh now and until it had time to report. */
  const settle = useCallback(async () => {
    setSettling((n) => n + 1);
    await refresh();
  }, [refresh]);
  useEffect(() => {
    if (settling === 0) return;
    const timer = setTimeout(() => setSettling(0), SETTLE_MS);
    return () => clearTimeout(timer);
  }, [settling]);

  useEffect(() => {
    if (!clones || clones.settled) return;
    const timer = setTimeout(() => setClones({ ...clones, settled: true }), SETTLE_MS);
    return () => clearTimeout(timer);
  }, [clones]);

  usePolling(hasLiveWork(profiles) || settling > 0, refresh);

  const banner = selected ? profileBanner(selected) : null;
  const runningJob = banner?.kind === 'indexing' ? banner.run.job_id : null;
  const job = useJob(
    runningJob ?? (selected ? startedJobs[selected.id] ?? null : null),
    () => void refresh(),
  );
  // Follow a running job to its end, so its outcome is still told afterwards.
  useEffect(() => {
    if (selected && runningJob !== null) {
      setStartedJobs((m) => (m[selected.id] === runningJob ? m : { ...m, [selected.id]: runningJob }));
    }
  }, [selected?.id, runningJob]);

  const coreSymbols = useCoreSymbols(selected);


  // --- Selection, kept in the URL ---------------------------------------------

  const select = useCallback((name: string | null, replace = false) => {
    setSelectedName(name);
    const url = name === null ? location.pathname : profileHref(name);
    if (replace) history.replaceState(null, '', url);
    else history.pushState(null, '', url);
  }, []);

  useEffect(() => {
    if (requested === null && selectedName !== null) select(selectedName, true);
    const onPop = () => {
      const name = new URLSearchParams(location.search).get('profile');
      if (name) setSelectedName(name);
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  // --- Actions ----------------------------------------------------------------

  const close = () => setDialog(null);

  /**
   * The one way this page starts an index run. The server refuses it while a
   * clone runs; clones just started here are not running yet, so the page
   * itself waits for them.
   */
  async function startIndexRun<T>(
    toIndex: (p: WorkspaceProfile) => boolean, url: string, body: object,
  ): Promise<SubmitResult<T>> {
    const blocker = cloningBlocker(profiles.filter(toIndex), clones);
    if (blocker) return { ok: false, status: 0, data: {} as T, error: blocker };
    return submitJson<T>(url, { method: 'POST', body });
  }

  async function indexProfile(p: WorkspaceProfile, options: IndexOptions) {
    await run(`index-${p.id}`, async () => {
      const r = await startIndexRun<{ job_id?: number | null; message?: string }>(
        (x) => x.id === p.id, `/api/repos/profiles/${p.id}/index`, indexBody(options),
      );
      if (r.ok) {
        const jobId = r.data.job_id;
        if (jobId != null) setStartedJobs((m) => ({ ...m, [p.id]: jobId }));
        flash(r.data.message ?? `Indexing ${p.name}.`);
      } else {
        flash(r.error!, { error: true, timeoutMs: 10000 });
      }
      await settle();
    });
  }

  async function cloneAll(p: WorkspaceProfile) {
    await run(`clone-${p.id}`, async () => {
      const before = new Map((p.repos ?? []).filter((r) => r.checkout === 'missing')
        .map((r) => [r.id, r.clone_status ?? null]));
      // Known before the request is answered, so no index run starts meanwhile.
      setClones({ profileId: p.id, before, settled: false });
      const r = await submitJson<{ total?: number }>(
        `/api/repos/profiles/${p.id}/clone-all`, { method: 'POST', body: {}, fallback: 'Could not start the clones.' },
      );
      if (!r.ok) {
        setClones(null);
        flash(r.error!, { error: true });
        return;
      }
      if (r.data.total) flash(`Cloning ${repoCount(r.data.total)}.`);
      else {
        setClones(null);
        flash('No pending repositories to clone.');
      }
      await settle();
    });
  }

  // --- Render -----------------------------------------------------------------

  const repoTotal = profiles.reduce((n, p) => n + (p.repos?.length ?? 0), 0);
  const needing = profiles.filter(profileNeedsAttention).length;
  const allJobLive = isJobLive(data.all_job_status);

  return (
    <div data-testid="repos-workspace">
      <div className="flex flex-wrap items-center gap-3 mb-4">
        <div className="mr-auto">
          <h1 className="text-2xl font-bold text-gray-900">Profiles &amp; Repositories</h1>
          <p className="text-sm text-gray-600 mt-1" data-testid="workspace-summary">
            {plural(profiles.length, 'profile', 'profiles')}, {repoCount(repoTotal)}
            {repoTotal > 0 && (needing === 0 ? ', nothing needs attention' : `, ${plural(needing, 'profile needs', 'profiles need')} attention`)}
            {allJobLive && data.all_job_id != null && (
              <>, all profiles are being indexed by{' '}
                <a href={`/admin/operations#job-${data.all_job_id}`} className={LINK}>job #{data.all_job_id}</a>
              </>
            )}
          </p>
        </div>
        {repoTotal > 0 && (
          <button type="button" className={BTN} disabled={allJobLive} onClick={() => setDialog({ kind: 'index-all' })} data-testid="index-all-button">
            Index all...
          </button>
        )}
        <button type="button" className={BTN_PRIMARY} onClick={() => setDialog({ kind: 'create' })} data-testid="new-profile-button">
          New profile
        </button>
      </div>

      {loadError && (
        <div role="alert" data-testid="workspace-error" className="mb-4 flex flex-wrap items-center gap-3 bg-red-50 border border-red-200 text-red-800 px-4 py-3 rounded-xl text-sm">
          <span className="flex-1 break-words">Could not load the latest state: {loadError}</span>
          <button type="button" className={BTN} disabled={busy('reload')} onClick={() => void run('reload', refresh)}>Try again</button>
        </div>
      )}

      {profiles.length === 0 ? (!loadError && (
        <div data-testid="profiles-empty-state" className="bg-white rounded-xl border border-gray-200 py-12 text-center text-gray-600">
          <p className="font-medium text-gray-900">No profiles yet.</p>
          <p className="text-sm mt-1">Create a profile, then add its repositories.</p>
        </div>
      )) : (
        <div className="grid gap-4 items-start lg:grid-cols-[16rem_minmax(0,1fr)] xl:grid-cols-[18rem_minmax(0,1fr)]">
          <ProfileList profiles={profiles} selectedId={selected?.id ?? null} onSelect={select} />
          {selected ? (
            <ProfileDetail
              key={selected.id}
              profile={selected}
              profiles={profiles}
              tenantNames={tenantNames}
              sshKeyNames={Object.fromEntries(sshKeys.map((k) => [k.id, k.name]))}
              coreSymbols={coreSymbols}
              cloning={busy(`clone-${selected.id}`)}
              onSelect={select}
              onOpen={setDialog}
              onCloneAll={() => void cloneAll(selected)}
              banner={
                <StatusBanner
                  profile={selected}
                  job={job}
                  clones={clones?.profileId === selected.id
                    ? cloneProgress(clones, selected.repos ?? []) : null}
                  cloning={isProfileCloning(selected, clones)}
                  starting={busy(`index-${selected.id}`)}
                  onIndex={(o) => void indexProfile(selected, o)}
                  onAdd={() => setDialog({ kind: 'add-repos' })}
                />
              }
            />
          ) : (
            <div data-testid="profile-not-found" className="bg-white rounded-xl border border-gray-200 p-8 text-center text-sm text-gray-600">
              {selectedName ? <>There is no profile named <strong>{selectedName}</strong>.</> : 'No profile selected.'}{' '}
              Choose one from the list.
            </div>
          )}
        </div>
      )}

      {dialog?.kind === 'create' && (
        <CreateProfileDialog
          profiles={profiles}
          versions={allVersions}
          tenants={tenants}
          tenantNames={tenantNames}
          onClose={close}
          onCreated={async (name) => {
            await refresh();
            select(name);
            flash(`Profile ${name} created.`);
          }}
        />
      )}
      {dialog?.kind === 'index-all' && (
        <IndexAllDialog
          profileCount={profiles.length}
          start={(body) => startIndexRun(() => true, '/api/repos/index-all', body)}
          onClose={close}
          onStarted={async (jobId) => {
            flash(`Job #${jobId} started: indexing all profiles.`);
            await settle();
          }}
        />
      )}
      {selected && dialog?.kind === 'edit' && (
        <EditProfileDialog
          profile={selected}
          parent={profiles.find((p) => p.id === selected.parent_profile_id) ?? null}
          versions={allVersions}
          tenantNames={tenantNames}
          onClose={close}
          onSaved={async (name) => {
            // The selection is by name: rename it here together with the row.
            setData((d) => ({
              ...d, profiles: d.profiles.map((p) => (p.id === selected.id ? { ...p, name } : p)),
            }));
            select(name, true);
            await refresh();
            flash('Profile updated.');
          }}
        />
      )}
      {selected && dialog?.kind === 'parent' && (
        <ChangeParentDialog
          profile={selected}
          profiles={profiles}
          onClose={close}
          onChanged={async () => {
            await refresh();
            flash('Parent changed.');
          }}
        />
      )}
      {selected && dialog?.kind === 'delete' && (
        <DeleteProfileDialog
          profile={selected}
          profiles={profiles}
          onClose={close}
          onDeleted={async () => {
            close();
            const rest = profiles.filter((p) => p.id !== selected.id);
            const parent = rest.find((p) => p.id === selected.parent_profile_id);
            select(parent?.name ?? firstListed(rest), true);
            await refresh();
            flash(`Profile ${selected.name} deleted.`);
          }}
        />
      )}
      {selected && dialog?.kind === 'add-repos' && (
        <AddReposDialog
          profile={selected}
          profiles={profiles}
          sshKeys={sshKeys}
          cloning={isProfileCloning(selected, clones)}
          onClose={close}
          onAdded={async ({ added, refused, index }) => {
            // With a refused row the dialog itself tells the outcome.
            if (refused === 0) flash(`${repoCount(added)} added to ${selected.name}.`);
            if (added > 0 && index) await indexProfile(selected, DEFAULT_INDEX_OPTIONS);
            else await refresh();
          }}
        />
      )}
      {dialog?.kind === 'edit-repo' && (
        <EditRepoDialog
          repo={dialog.repo}
          sshKeys={sshKeys}
          onClose={close}
          onSaved={async (fields) => {
            await refresh();
            flash(fields.length ? `Repository updated: ${fields.join(', ')}.` : 'Nothing changed.');
          }}
        />
      )}
      {selected && dialog?.kind === 'delete-repo' && (
        <ConfirmDialog
          title={`Remove ${repoShortName(dialog.repo.url)}?`}
          testid="delete-repo-dialog"
          label="Remove repository"
          danger
          request={() => submitJson(`/api/repos/repos/${dialog.repo.id}`, { method: 'DELETE', body: {} })}
          onClose={close}
          onDone={async () => {
            await refresh();
            flash('Repository removed.');
          }}
        >
          This removes branch {dialog.repo.branch} of <span className="font-mono break-words"><Wrapping text={dialog.repo.url} /></span> from{' '}
          {selected.name}. Modules that no other repository provides leave the index. This cannot be undone.
        </ConfirmDialog>
      )}
      {selected && dialog?.kind === 'reset-embed' && (
        <ConfirmDialog
          title={`Re-embed ${repoShortName(dialog.repo.url)}?`}
          testid="reset-embed-dialog"
          label="Re-embed"
          request={() => startIndexRun(
            (p) => p.id === selected.id, `/api/repos/repos/${dialog.repo.id}/reset-embed`, {},
          )}
          onClose={close}
          onDone={async (d: { job_id: number }) => {
            setStartedJobs((m) => ({ ...m, [selected.id]: d.job_id }));
            flash(`Job #${d.job_id} started: re-embedding ${repoShortName(dialog.repo.url)}.`);
            await settle();
          }}
        >
          An index run of {selected.name} starts, reads this repository again from the beginning and
          computes all its embeddings again. This may take several minutes.
        </ConfirmDialog>
      )}
    </div>
  );
}

function ProfileDetail({
  profile, profiles, tenantNames, sshKeyNames, coreSymbols, cloning, banner, onSelect, onOpen, onCloneAll,
}: {
  profile: WorkspaceProfile;
  profiles: WorkspaceProfile[];
  tenantNames: TenantNames;
  sshKeyNames: Record<number, string>;
  coreSymbols: number | undefined;
  cloning: boolean;
  banner: React.ReactNode;
  onSelect: (name: string) => void;
  onOpen: (d: OpenDialog) => void;
  onCloneAll: () => void;
}) {
  const repos = profile.repos ?? [];
  const ancestors = ancestorsOf(profile, profiles);
  const inherited = inheritedFrom(profile, profiles);
  const leak = privateAncestorOfShared(profile, profiles);

  const link = (p: WorkspaceProfile) => (
    <a
      href={profileHref(p.name)}
      className={LINK}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        onSelect(p.name);
      }}
    >{p.name}</a>
  );

  return (
    <section
      aria-label={`Profile ${profile.name}`}
      data-testid="profile-detail"
      data-profile-id={profile.id}
      className="bg-white rounded-xl border border-gray-200 shadow-sm p-5 min-w-0"
    >
      {ancestors.length > 0 && (
        <nav aria-label="Inherits from" data-testid="profile-breadcrumb" className="text-xs text-gray-600 mb-1">
          {ancestors.map((a) => <span key={a.id}>{link(a)} <span aria-hidden="true">/</span> </span>)}
          <span aria-current="page">{profile.name}</span>
        </nav>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-xl font-bold text-gray-900 break-all" data-testid="profile-name">{profile.name}</h2>
        <Badge tone="mute">Odoo {profile.odoo_version}</Badge>
        <Badge tone={profile.tenant_id == null ? 'warn' : 'info'} testid="profile-visibility-badge">
          {visibilityLabel(profile, tenantNames)}
        </Badge>
        {coreSymbols !== undefined && (
          <Badge
            tone={coreSymbols > 0 ? 'mute' : 'warn'}
            testid="core-index-badge"
            title={`Symbols of the Odoo ${profile.odoo_version} framework itself in the index`}
          >
            {coreSymbols > 0 ? `Core API: ${coreSymbols.toLocaleString('en-US')} symbols` : 'Core API not indexed'}
          </Badge>
        )}
        <div className="ml-auto flex items-center gap-2">
          <button type="button" className={BTN} onClick={() => onOpen({ kind: 'edit' })} data-testid={`edit-profile-button-${profile.id}`}>Edit</button>
          <ActionMenu
            label={`More actions for ${profile.name}`}
            testid="profile-menu"
            items={[
              { label: 'Change parent', testid: 'change-parent-button', onSelect: () => onOpen({ kind: 'parent' }) },
              {
                label: 'Clone all pending', testid: 'clone-all-button', onSelect: onCloneAll,
                disabled: cloning || !repos.some((r) => r.checkout === 'missing'),
                title: 'Clone every repository of this profile that is not cloned yet',
              },
              { label: 'Delete profile', testid: `delete-profile-button-${profile.id}`, danger: true, onSelect: () => onOpen({ kind: 'delete' }) },
            ]}
          />
        </div>
      </div>
      {profile.description && <p className="text-sm text-gray-600 mt-1">{profile.description}</p>}
      {leak && (
        <p data-testid="profile-visibility-warning" className="text-sm text-red-700 mt-1">
          Shared with every key, but its ancestor {leak.name} is private: assign this profile to{' '}
          {visibilityLabel(leak, tenantNames).replace('Private: ', '')} on the{' '}
          <a href="/admin/tenants" className={LINK}>Tenants page</a>.
        </p>
      )}

      <div className="my-4">{banner}</div>

      {repos.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-3 mb-2">
            <h3 className="text-base font-semibold text-gray-800 mr-auto">Repositories ({repos.length})</h3>
            <button type="button" className={BTN} onClick={() => onOpen({ kind: 'add-repos' })} data-testid="add-repos-button">Add repositories</button>
          </div>
          <RepoTable
            repos={repos}
            sshKeyNames={sshKeyNames}
            onEdit={(repo) => onOpen({ kind: 'edit-repo', repo })}
            onResetEmbed={(repo) => onOpen({ kind: 'reset-embed', repo })}
            onDelete={(repo) => onOpen({ kind: 'delete-repo', repo })}
          />
        </>
      )}
      {ancestors.length > 0 && (
        <p data-testid="profile-inherited" className="text-sm text-gray-600 mt-3">
          {inherited.length === 0 ? 'Its parent profiles have no repositories.' : (
            <>
              Inherits {repoCount(inherited.reduce((n, x) => n + x.count, 0))}:{' '}
              {inherited.map((x, i) => (
                <span key={x.profile.id}>{i > 0 && ', '}{x.count} from {link(x.profile)}</span>
              ))}.
            </>
          )}
        </p>
      )}
    </section>
  );
}
