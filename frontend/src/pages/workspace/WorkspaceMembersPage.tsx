import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AppTable, type AppTableColumn } from "@/components/common/AppTable";
import { PageTabs } from "@/components/common/PageTabs";
import { clearSession } from "@/lib/auth";
import {
  useCandidatePrincipals,
  useCreateWorkspaceUser,
  useInviteToWorkspace,
  useMe,
  useMyWorkspaces,
  useRemoveWorkspaceMember,
  useUpdateMemberRole,
  useAssignWorkspacePrincipal,
  useUsers,
  useWorkspaceMembers,
  useWorkspacesAdmin,
  type CandidatePrincipalOut,
  type UserListItem,
  type WorkspaceMemberOut,
} from "@/lib/userManagerApi";
import { AccountShell } from "@/pages/account/AccountConsolePage";

const ROLES = [
  { id: "workspace_admin", label: "Workspace Admin", hint: "Manages members and settings for this workspace." },
  { id: "analyst", label: "Analyst", hint: "Builds and runs work in this workspace." },
  { id: "business_viewer", label: "Business Viewer", hint: "Views dashboards and published work." },
];

type MemberFilter = "all" | "user" | "group" | "service_principal";
type AddMode = "user" | "group" | "service_principal" | "create" | "invite";

function roleLabel(roleId: string) {
  return ROLES.find((role) => role.id === roleId)?.label || roleId.replace(/_/g, " ");
}

function typeLabel(type: string) {
  if (type === "user") return "User";
  if (type === "group") return "Group";
  if (type === "service_principal") return "Service Principal";
  return type;
}

function memberName(member: WorkspaceMemberOut) {
  return member.display_name || member.email || member.client_id || "Unnamed";
}

function matchesWords(query: string, values: Array<string | null | undefined>) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  const haystack = values.filter(Boolean).join(" ").toLowerCase();
  return words.every((word) => haystack.includes(word));
}

function plural(type: string) {
  if (type === "user") return "users";
  if (type === "group") return "groups";
  if (type === "service_principal") return "service principals";
  return "records";
}

function directoryChoices(
  candidates: CandidatePrincipalOut[],
  accountUsers: UserListItem[],
  members: WorkspaceMemberOut[],
): CandidatePrincipalOut[] {
  const memberIds = new Set(members.flatMap((member) => [member.principal_id, member.user_id].filter(Boolean)));
  const byId = new Map<string, CandidatePrincipalOut>();
  for (const item of candidates) {
    if (!memberIds.has(item.id)) byId.set(item.id, item);
  }
  for (const user of accountUsers) {
    if (user.status === "deactivated" || memberIds.has(user.id) || byId.has(user.id)) continue;
    byId.set(user.id, {
      id: user.id,
      type: "user",
      display_name: user.display_name || user.email,
      email_or_client_id: user.email,
    });
  }
  return [...byId.values()];
}

export default function WorkspaceMembersPage() {
  const { workspaceId = "" } = useParams();
  const navigate = useNavigate();
  const { data: me } = useMe();
  const isAccountAdmin = Boolean(me?.account_role === "account_admin" || me?.is_account_admin);
  const { data: adminWorkspaces = [] } = useWorkspacesAdmin();
  const { data: myWorkspaces = [] } = useMyWorkspaces();
  const { data: members = [], isLoading } = useWorkspaceMembers(workspaceId);
  const { data: candidates = [], isLoading: candidatesLoading } = useCandidatePrincipals(workspaceId);
  const { data: accountUsers = [], isLoading: usersLoading } = useUsers(isAccountAdmin);
  const choices = useMemo(
    () => directoryChoices(candidates, accountUsers, members),
    [candidates, accountUsers, members],
  );
  const assignPrincipal = useAssignWorkspacePrincipal(workspaceId);
  const invite = useInviteToWorkspace(workspaceId);
  const createUser = useCreateWorkspaceUser(workspaceId);
  const updateRole = useUpdateMemberRole(workspaceId);
  const remove = useRemoveWorkspaceMember(workspaceId);

  const workspaceName = adminWorkspaces.find((item) => item.id === workspaceId)?.name
    || myWorkspaces.find((item) => item.workspace_id === workspaceId)?.workspace_name
    || "Workspace";
  const currentMember = members.find((member) => member.principal_id === me?.id || member.user_id === me?.id);
  const canManage = Boolean(isAccountAdmin || currentMember?.role_id === "workspace_admin");

  const [filter, setFilter] = useState<MemberFilter>("all");
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(false);
  const [roleTarget, setRoleTarget] = useState<WorkspaceMemberOut | null>(null);
  const [removeTarget, setRemoveTarget] = useState<WorkspaceMemberOut | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);

  const visibleMembers = useMemo(() => {
    const query = search.trim().toLowerCase();
    return members.filter((member) => {
      if (filter !== "all" && member.principal_type !== filter) return false;
      if (!query) return true;
      return [memberName(member), member.email, member.client_id, roleLabel(member.role_id), typeLabel(member.principal_type)]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(query));
    });
  }, [members, filter, search]);

  const columns: AppTableColumn<WorkspaceMemberOut>[] = [
    {
      key: "name",
      header: "Name",
      render: (member) => (
        <div>
          <div style={{ fontWeight: 500 }}>{memberName(member)}</div>
          {(member.email || member.client_id) && (
            <div style={{ fontSize: "0.74rem", color: "var(--color-text-muted)", marginTop: 2 }}>{member.email || member.client_id}</div>
            )}
          </div>
      ),
    },
    { key: "type", header: "Type", render: (member) => <span>{typeLabel(member.principal_type)}</span> },
    { key: "role", header: "Role", render: (member) => <span>{roleLabel(member.role_id)}</span> },
    {
      key: "added",
      header: "Added",
      render: (member) => <span style={{ color: "var(--color-text-muted)" }}>{new Date(member.granted_at).toLocaleString()}</span>,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (member) => canManage ? (
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }} onClick={(event) => event.stopPropagation()}>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => setRoleTarget(member)}>Change role</button>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => setRemoveTarget(member)}>Remove</button>
        </div>
      ) : null,
    },
  ];

  const page = (
    <>
      <header className="app-topbar">
        <nav className="dbx-header-breadcrumbs" aria-label="Breadcrumb" style={{ margin: 0 }}>
          {isAccountAdmin && (
            <>
              <button type="button" className="dbx-breadcrumb-item" onClick={() => navigate("/account?section=workspaces")}>Workspaces</button>
              <span className="dbx-breadcrumb-sep">/</span>
            </>
          )}
          <span className="dbx-breadcrumb-current">{workspaceName}</span>
        </nav>
        <div className="app-topbar-actions">
          <button type="button" className="btn btn-outline" onClick={() => navigate("/")}>Back to app</button>
          <button type="button" className="btn btn-outline" onClick={() => { clearSession(); navigate("/login"); }}>Log out</button>
      </div>
      </header>
      <div className="app-content">
        <div className="account-record-page">
          <div className="page-header">
              <div>
              <h1 className="page-title">Members</h1>
              <p className="page-subtitle">Users, groups, and service principals in {workspaceName}.</p>
            </div>
            {canManage && (
              <button type="button" className="btn btn-primary" onClick={() => { setAdding(true); setNotice(null); }}>Add member</button>
            )}
          </div>

          {notice && <p className="page-subtitle" style={{ marginTop: 0 }}>{notice}</p>}

          <PageTabs
            tabs={[
              { value: "all", label: "All" },
              { value: "user", label: "Users" },
              { value: "group", label: "Groups" },
              { value: "service_principal", label: "Service Principals" },
            ]}
            value={filter}
            onChange={setFilter}
          />
          <div className="account-field" style={{ maxWidth: 320, marginBottom: 12 }}>
            <input className="form-input" value={search} placeholder="Search members" onChange={(event) => setSearch(event.target.value)} />
          </div>
          <AppTable
            columns={columns}
            rows={visibleMembers}
            rowKey={(member) => member.assignment_id}
            isLoading={isLoading}
            emptyText="No members."
            onRowClick={(member) => {
              if (isAccountAdmin && member.principal_type === "user" && member.user_id) navigate(`/account/users/${member.user_id}`);
            }}
          />
        </div>
          </div>

      {adding && (
        <AddMemberDialog
          workspaceName={workspaceName}
          candidates={choices}
          members={members}
          loading={candidatesLoading || (isAccountAdmin && usersLoading)}
          pending={assignPrincipal.isPending || invite.isPending || createUser.isPending}
          inviteUrl={inviteUrl}
          onClose={() => { setAdding(false); setInviteUrl(null); }}
          onAddExisting={async (principal, roleId) => {
            await assignPrincipal.mutateAsync({ principal_id: principal.id, principal_type: principal.type, role_id: roleId });
            setNotice(`${principal.display_name} added to ${workspaceName} as ${roleLabel(roleId)}.`);
            setAdding(false);
          }}
          onCreate={async (payload) => {
            await createUser.mutateAsync(payload);
            setNotice(`${payload.display_name} created and added to ${workspaceName}.`);
            setAdding(false);
          }}
          onInvite={async (email, roleId) => {
            const result = await invite.mutateAsync({ emailOrUserId: email, roleId }) as { type?: string; invite_url?: string };
            if (result.type === "invited" && result.invite_url) {
              setInviteUrl(result.invite_url);
              setNotice(`Invite created for ${email}.`);
            } else {
              setNotice(`${email} added to ${workspaceName}.`);
              setAdding(false);
            }
          }}
        />
      )}

      {roleTarget && (
        <RoleDialog
          member={roleTarget}
          pending={updateRole.isPending}
          onClose={() => setRoleTarget(null)}
          onSave={async (roleId) => {
            await updateRole.mutateAsync({ principalId: roleTarget.principal_id, roleId });
            setNotice(`${memberName(roleTarget)} is now ${roleLabel(roleId)}.`);
            setRoleTarget(null);
          }}
        />
      )}

      {removeTarget && (
        <ConfirmDialog
          title="Remove member"
          message={`Remove ${memberName(removeTarget)} from ${workspaceName}?`}
          confirmLabel="Remove"
          pending={remove.isPending}
          onClose={() => setRemoveTarget(null)}
          onConfirm={async () => {
            await remove.mutateAsync(removeTarget.principal_id);
            setNotice(`${memberName(removeTarget)} removed from ${workspaceName}.`);
            setRemoveTarget(null);
          }}
        />
      )}
    </>
  );

  if (!isAccountAdmin) {
    return <div className="app-shell"><main className="app-main">{page}</main></div>;
  }

  return (
    <AccountShell section="workspaces" onSelectSection={(section) => navigate(section === "identity" ? "/account" : `/account?section=${section}`)}>
      {page}
    </AccountShell>
  );
}

function AddMemberDialog({
  workspaceName,
  candidates,
  members,
  loading,
  pending,
  inviteUrl,
  onClose,
  onAddExisting,
  onCreate,
  onInvite,
}: {
  workspaceName: string;
  candidates: CandidatePrincipalOut[];
  members: WorkspaceMemberOut[];
  loading: boolean;
  pending: boolean;
  inviteUrl: string | null;
  onClose: () => void;
  onAddExisting: (principal: CandidatePrincipalOut, roleId: string) => Promise<void>;
  onCreate: (payload: { email: string; display_name: string; password: string; role_id: string }) => Promise<void>;
  onInvite: (email: string, roleId: string) => Promise<void>;
}) {
  const [mode, setMode] = useState<AddMode>("user");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [roleId, setRoleId] = useState("analyst");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  useDialogDismiss(onClose);

  const listed = useMemo(() => {
    if (mode === "create" || mode === "invite") return [];
    return candidates.filter((item) => item.type === mode && matchesWords(query, [item.display_name, item.email_or_client_id]));
  }, [candidates, mode, query]);

  const alreadyMembers = useMemo(() => {
    if (mode !== "user" || !query.trim()) return [];
    const availableIds = new Set(listed.map((item) => item.id));
    return members.filter((member) => {
      if (member.principal_type !== "user") return false;
      if (availableIds.has(member.principal_id) || (member.user_id && availableIds.has(member.user_id))) return false;
      return matchesWords(query, [memberName(member), member.email]);
    });
  }, [listed, members, mode, query]);

  const selected = listed.find((item) => item.id === selectedId) || null;
  const role = ROLES.find((item) => item.id === roleId) || ROLES[1];

  const submit = async () => {
    setError(null);
    try {
      if (mode === "create") {
        if (!email.trim() || !displayName.trim() || password.length < 8) {
          setError("Enter a name, an email, and a password of at least 8 characters.");
          return;
        }
        await onCreate({ email: email.trim(), display_name: displayName.trim(), password, role_id: roleId });
        return;
      }
      if (mode === "invite") {
        if (!email.trim()) {
          setError("Enter an email address.");
          return;
        }
        await onInvite(email.trim(), roleId);
        return;
      }
      if (!selected) {
        setError(`Select a ${typeLabel(mode).toLowerCase()}.`);
        return;
      }
      await onAddExisting(selected, roleId);
    } catch (err: unknown) {
      setError(messageFrom(err, "Could not add this member."));
    }
  };

  return (
    <Modal title="Add member" onClose={onClose}>
      {inviteUrl ? (
        <>
          <p className="page-subtitle" style={{ margin: 0 }}>Send this invite link to the user.</p>
          <p className="page-subtitle" style={{ margin: 0, wordBreak: "break-all" }}>{inviteUrl}</p>
          <div className="catalog-modal-footer">
            <button type="button" className="btn btn-outline" onClick={() => navigator.clipboard.writeText(inviteUrl)}>Copy link</button>
            <button type="button" className="btn btn-primary" onClick={onClose}>Done</button>
              </div>
        </>
      ) : (
        <>
          <PageTabs
            tabs={[
              { value: "user", label: "Users" },
              { value: "group", label: "Groups" },
              { value: "service_principal", label: "Service Principals" },
              { value: "create", label: "Create user" },
              { value: "invite", label: "Invite" },
            ]}
            value={mode}
            onChange={(next) => { setMode(next); setSelectedId(null); setError(null); }}
          />
          {(mode === "user" || mode === "group" || mode === "service_principal") && (
            <>
              <input
                className="form-input"
                value={query}
                autoFocus
                placeholder={`Type a ${typeLabel(mode).toLowerCase()} name`}
                onChange={(event) => { setQuery(event.target.value); setSelectedId(null); }}
              />
              <div className="account-person-list" style={{ margin: 0 }}>
                {listed.length === 0 && alreadyMembers.length === 0 && (
                  <p className="page-subtitle" style={{ padding: "0.75rem" }}>
                    {loading
                      ? `Loading ${plural(mode)}…`
                      : query.trim()
                        ? `No ${plural(mode)} match that name.`
                        : `No ${plural(mode)} available.`}
                  </p>
                )}
                {listed.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`account-person-option${selectedId === item.id ? " is-selected" : ""}`}
                    onClick={() => setSelectedId(item.id)}
                  >
                    <span>
                      <strong>{item.display_name}</strong>
                      <span style={{ display: "block", fontSize: "0.75rem", color: "var(--color-text-muted)" }}>{item.email_or_client_id || typeLabel(item.type)}</span>
                    </span>
                    <span style={{ fontSize: "0.75rem", color: "var(--color-text-muted)" }}>{selectedId === item.id ? "Selected" : "Select"}</span>
                  </button>
                ))}
                {alreadyMembers.map((member) => (
                  <div key={member.assignment_id} className="account-person-option" style={{ cursor: "default" }}>
                    <span>
                      <strong>{memberName(member)}</strong>
                      <span style={{ display: "block", fontSize: "0.75rem", color: "var(--color-text-muted)" }}>{member.email || "User"}</span>
                    </span>
                    <span style={{ fontSize: "0.75rem", color: "var(--color-text-muted)" }}>Already in this workspace</span>
                  </div>
                ))}
                              </div>
            </>
          )}
          {mode === "create" && (
            <>
              <label className="account-field" style={{ marginTop: 0 }}>
                <span className="account-field-label">Name</span>
                <input className="form-input" value={displayName} onChange={(event) => setDisplayName(event.target.value)} />
              </label>
              <label className="account-field">
                <span className="account-field-label">Email</span>
                <input className="form-input" type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
              </label>
              <label className="account-field">
                <span className="account-field-label">Password</span>
                <input className="form-input" type="password" value={password} onChange={(event) => setPassword(event.target.value)} />
              </label>
            </>
          )}
          {mode === "invite" && (
            <label className="account-field" style={{ marginTop: 0 }}>
              <span className="account-field-label">Email</span>
              <input className="form-input" type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
                    </label>
          )}
          <label className="account-field" style={{ marginTop: 0 }}>
            <span className="account-field-label">Role in {workspaceName}</span>
            <select className="form-input" value={roleId} onChange={(event) => setRoleId(event.target.value)}>
              {ROLES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                    </select>
          </label>
          <p className="page-subtitle" style={{ margin: 0 }}>{role.hint}</p>
          {error && <p className="page-subtitle" style={{ margin: 0, color: "var(--color-danger)" }}>{error}</p>}
          <div className="catalog-modal-footer">
            <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
            <button type="button" className="btn btn-primary" disabled={pending} onClick={submit}>{pending ? "Saving…" : "Add member"}</button>
                  </div>
        </>
      )}
    </Modal>
  );
}

function RoleDialog({
  member,
  pending,
  onClose,
  onSave,
}: {
  member: WorkspaceMemberOut;
  pending: boolean;
  onClose: () => void;
  onSave: (roleId: string) => Promise<void>;
}) {
  const [roleId, setRoleId] = useState(member.role_id);
  const [error, setError] = useState<string | null>(null);
  useDialogDismiss(onClose);
  const role = ROLES.find((item) => item.id === roleId);

  return (
    <Modal title="Change role" onClose={onClose}>
      <p className="page-subtitle" style={{ margin: 0 }}>{memberName(member)}</p>
      <label className="account-field" style={{ marginTop: 0 }}>
        <span className="account-field-label">Role</span>
        <select className="form-input" value={ROLES.some((item) => item.id === roleId) ? roleId : "analyst"} onChange={(event) => setRoleId(event.target.value)}>
          {ROLES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      {role && <p className="page-subtitle" style={{ margin: 0 }}>{role.hint}</p>}
      {error && <p className="page-subtitle" style={{ margin: 0, color: "var(--color-danger)" }}>{error}</p>}
      <div className="catalog-modal-footer">
        <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
                    <button
                      type="button"
          className="btn btn-primary"
          disabled={pending}
          onClick={async () => {
            try {
              await onSave(roleId);
            } catch (err: unknown) {
              setError(messageFrom(err, "Could not change the role."));
            }
          }}
        >
          {pending ? "Saving…" : "Save"}
                    </button>
                  </div>
    </Modal>
  );
}

function ConfirmDialog({
  title,
  message,
  confirmLabel,
  pending,
  onClose,
  onConfirm,
}: {
  title: string;
  message: string;
  confirmLabel: string;
  pending: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}) {
  const [error, setError] = useState<string | null>(null);
  useDialogDismiss(onClose);
  return (
    <Modal title={title} onClose={onClose}>
      <p className="page-subtitle" style={{ margin: 0 }}>{message}</p>
      {error && <p className="page-subtitle" style={{ margin: 0, color: "var(--color-danger)" }}>{error}</p>}
      <div className="catalog-modal-footer">
        <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
                    <button
                      type="button"
          className="btn btn-primary"
          disabled={pending}
          onClick={async () => {
            try {
              await onConfirm();
            } catch (err: unknown) {
              setError(messageFrom(err, "Could not remove this member."));
            }
          }}
        >
          {pending ? "Removing…" : confirmLabel}
                    </button>
                  </div>
    </Modal>
  );
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="catalog-modal-overlay" onClick={onClose}>
      <div className="catalog-modal" role="dialog" aria-modal="true" aria-label={title} onClick={(event) => event.stopPropagation()} style={{ maxWidth: 640 }}>
        <div className="catalog-modal-header">
          <h3>{title}</h3>
          <button type="button" className="btn btn-outline btn-sm" onClick={onClose}>Close</button>
        </div>
        {children}
      </div>
    </div>
  );
}

function useDialogDismiss(onClose: () => void) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
}

function messageFrom(err: unknown, fallback: string) {
  if (typeof err === "object" && err && "response" in err) {
    const detail = (err as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    if (typeof detail === "string") return detail;
  }
  return err instanceof Error ? err.message : fallback;
}
