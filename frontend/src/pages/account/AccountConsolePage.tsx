import React, { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Building2, HardDrive, ScrollText, Settings, Users, type LucideIcon } from "lucide-react";
import { CompassXLogo } from "@/components/common/CompassXLogo";
import {
  useMe, useUsers, useCreateUser, useInvites, useGroups, useWorkspacesAdmin, useAuditLog,
  useSuspendUser, useReactivateUser, useCreateInvite, useRevokeInvite,
  useCreateGroup, useAddGroupMember, useRemoveGroupMember, changeAccountRole,
  type UserListItem, type InviteOut, type GroupOut, type WorkspaceAdminOut, type AuditLogItem, type InviteIn,
} from "../../lib/userManagerApi";
import { clearSession } from "../../lib/auth";
import { AppTable, type AppTableColumn } from "@/components/common/AppTable";
import { PageTabs } from "@/components/common/PageTabs";
import AccountSettingsPage from "./AccountSettingsPage";
import { ServicePrincipalsTab } from "./ServicePrincipalsTab";
import { GroupDetailsPanel } from "./GroupDetailsPanel";
import StorageSection from "./StorageSection";

const IDENTITY_TABS = ["Users", "Groups", "Service Principals", "Invites"] as const;
type IdentityTab = typeof IDENTITY_TABS[number];
export type Section = "identity" | "workspaces" | "audit" | "storage" | "settings";

const SIDE_ITEMS: { id: Section; label: string; icon: LucideIcon }[] = [
  { id: "identity", label: "Identity", icon: Users },
  { id: "workspaces", label: "Workspaces", icon: Building2 },
  { id: "storage", label: "Storage", icon: HardDrive },
  { id: "audit", label: "Audit", icon: ScrollText },
  { id: "settings", label: "Settings", icon: Settings },
];

function readSection(params: URLSearchParams): Section {
  const section = params.get("section");
  if (section === "workspaces" || section === "audit" || section === "storage" || section === "settings" || section === "identity") return section;
  if (params.get("tab") === "settings") return "settings";
  return "identity";
}

const STATUS_COLOR: Record<string, string> = {
  active: "var(--color-success)",
  invited: "var(--color-warning)",
  suspended: "var(--color-danger)",
  deactivated: "var(--color-text-subtle)",
};

function Chip({ label, color }: { label: string; color?: string }) {
  return (
    <span
      style={{
        textTransform: "uppercase",
        fontSize: "0.70rem",
        fontWeight: 500,
        letterSpacing: "0.03em",
        padding: "2px 7px",
        borderRadius: 4,
        background: "var(--color-surface-hover, #f1f5f9)",
        color: color || "var(--color-text-muted)",
        border: "1px solid var(--color-border)",
      }}
    >
      {label.replace(/_/g, " ")}
    </span>
  );
}

const formPanel: React.CSSProperties = {
  border: "1px solid var(--color-border)",
  borderRadius: "var(--radius)",
  padding: 16,
  marginBottom: 16,
  background: "var(--color-surface)",
};

/* ─── Users Tab ──────────────────────────────────────────────────────── */
function UsersTab() {
  const navigate = useNavigate();
  const { data: users = [], isLoading } = useUsers();
  const createUser = useCreateUser();
  const suspend = useSuspendUser();
  const reactivate = useReactivateUser();
  const [editingRole, setEditingRole] = useState<string | null>(null);
  const [roleMap, setRoleMap] = useState<Record<string, string>>({});

  const [showForm, setShowForm] = useState(false);
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [accountRole, setAccountRole] = useState("account_viewer");
  const [error, setError] = useState<string | null>(null);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !displayName.trim() || !password) return;
    if (password.length < 8) {
      setError("Password must be at least 8 characters");
      return;
    }

    try {
      await createUser.mutateAsync({
        email: email.trim(),
        display_name: displayName.trim(),
        password,
        account_role: accountRole,
      });
      setShowForm(false);
      setEmail("");
      setDisplayName("");
      setPassword("");
      setAccountRole("account_viewer");
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message || "Failed to create user");
    }
  };

  const handleRoleChange = async (userId: string, roleId: string) => {
    await changeAccountRole(userId, roleId);
    setEditingRole(null);
  };

  const columns: AppTableColumn<UserListItem>[] = [
    {
      key: "user",
      header: "User",
      render: (u) => (
        <div>
          <div style={{ fontWeight: 500 }}>{u.display_name || u.email}</div>
          <div style={{ fontSize: "0.74rem", color: "var(--color-text-muted)", marginTop: 2 }}>{u.email}</div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (u) => <Chip label={u.status} color={STATUS_COLOR[u.status]} />,
    },
    {
      key: "role",
      header: "Account Role",
      render: (u) => editingRole === u.id ? (
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <select
            className="input-field"
            style={{ width: "auto" }}
            value={roleMap[u.id] || u.account_role || ""}
            onClick={(event) => event.stopPropagation()}
            onChange={(e) => setRoleMap((m) => ({ ...m, [u.id]: e.target.value }))}
          >
            {["account_admin", "billing_admin", "account_viewer"].map((r) => (
              <option key={r} value={r}>{r.replace(/_/g, " ")}</option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={(event) => {
              event.stopPropagation();
              handleRoleChange(u.id, roleMap[u.id] || u.account_role || "");
            }}
          >
            Save
          </button>
          <button type="button" className="btn btn-outline btn-sm" onClick={(event) => { event.stopPropagation(); setEditingRole(null); }}>Cancel</button>
        </div>
      ) : (
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          {u.account_role ? <Chip label={u.account_role} /> : <span style={{ color: "var(--color-text-subtle)" }}>—</span>}
          <button type="button" className="btn btn-outline btn-sm" onClick={(event) => { event.stopPropagation(); setEditingRole(u.id); }}>Edit</button>
        </div>
      ),
    },
    {
      key: "workspaces",
      header: "Workspaces",
      width: 110,
      render: (u) => <span style={{ color: "var(--color-text-muted)" }}>{u.workspace_count}</span>,
    },
    {
      key: "last_login",
      header: "Last Login",
      render: (u) => (
        <span style={{ color: "var(--color-text-muted)" }}>
          {u.last_login_at ? new Date(u.last_login_at).toLocaleDateString() : "Never"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "",
      align: "right",
      width: 120,
      render: (u) => (
        <>
          {u.status === "active" && (
            <button type="button" className="btn btn-outline btn-sm" onClick={(event) => { event.stopPropagation(); suspend.mutate(u.id); }}>Suspend</button>
          )}
          {u.status === "suspended" && (
            <button type="button" className="btn btn-primary btn-sm" onClick={(event) => { event.stopPropagation(); reactivate.mutate(u.id); }}>Reactivate</button>
          )}
        </>
      ),
    },
  ];

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
        <button type="button" className="btn btn-primary" onClick={() => setShowForm((s) => !s)}>Add User</button>
      </div>
      {showForm && (
        <div style={formPanel}>
          <h3 className="page-title" style={{ fontSize: "1rem", marginBottom: 12 }}>Add user</h3>
          {error && (
            <div style={{ padding: "8px 12px", background: "var(--color-danger-bg)", color: "var(--color-danger)", borderRadius: "var(--radius)", fontSize: 13, marginBottom: 12 }}>
              {error}
            </div>
          )}
          <form onSubmit={handleCreateUser}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 12 }}>
              <div>
                <label className="label">Email Address</label>
                <input required className="input-field" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
              <div>
                <label className="label">Display Name</label>
                <input required className="input-field" type="text" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
              </div>
              <div>
                <label className="label">Initial Password</label>
                <input required className="input-field" type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
              </div>
              <div>
                <label className="label">Account Role</label>
                <select className="input-field" value={accountRole} onChange={(e) => setAccountRole(e.target.value)}>
                  <option value="account_viewer">Account Viewer</option>
                  <option value="billing_admin">Billing Admin</option>
                  <option value="account_admin">Account Admin</option>
                </select>
              </div>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="submit" className="btn btn-primary" disabled={createUser.isPending}>
                {createUser.isPending ? "Creating…" : "Create User"}
              </button>
              <button type="button" className="btn btn-outline" onClick={() => setShowForm(false)}>Cancel</button>
            </div>
          </form>
        </div>
      )}
      <AppTable
        columns={columns}
        rows={users}
        rowKey={(u) => u.id}
        isLoading={isLoading}
        emptyText="No users yet."
        onRowClick={(u) => navigate(`/account/users/${u.id}`)}
      />
    </div>
  );
}

/* ─── Invites Tab ────────────────────────────────────────────────────── */
function InvitesTab() {
  const { data: invites = [], isLoading } = useInvites();
  const create = useCreateInvite();
  const revoke = useRevokeInvite();
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<InviteIn>({ email: "", target_scope: "workspace", proposed_workspace_role_id: "analyst" });

  const handleCreate = async () => {
    await create.mutateAsync(form);
    setShowForm(false);
    setForm({ email: "", target_scope: "workspace", proposed_workspace_role_id: "analyst" });
  };

  const columns: AppTableColumn<InviteOut>[] = [
    {
      key: "email",
      header: "Email",
      render: (inv) => <span style={{ fontWeight: 500 }}>{inv.email}</span>,
    },
    {
      key: "scope",
      header: "Scope",
      render: (inv) => <span style={{ color: "var(--color-text-muted)" }}>{inv.target_scope}</span>,
    },
    {
      key: "role",
      header: "Role",
      render: (inv) => (
        <span style={{ color: "var(--color-text-muted)" }}>
          {(inv.proposed_workspace_role_id || inv.proposed_account_role_id || "—").replace(/_/g, " ")}
        </span>
      ),
    },
    {
      key: "expires",
      header: "Expires",
      render: (inv) => <span style={{ color: "var(--color-text-muted)" }}>{new Date(inv.expires_at).toLocaleDateString()}</span>,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (inv) => (
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          {inv.invite_url && (
            <button type="button" className="btn btn-outline btn-sm" onClick={() => navigator.clipboard.writeText(inv.invite_url)}>
              Copy Link
            </button>
          )}
          <button type="button" className="btn btn-danger btn-sm" onClick={() => revoke.mutate(inv.id)}>Revoke</button>
        </div>
      ),
    },
  ];

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
        <button type="button" className="btn btn-primary" onClick={() => setShowForm((s) => !s)}>Invite User</button>
      </div>
      {showForm && (
        <div style={formPanel}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 12 }}>
            <div>
              <label className="label">Email</label>
              <input className="input-field" type="email" value={form.email} onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))} />
            </div>
            <div>
              <label className="label">Scope</label>
              <select className="input-field" value={form.target_scope} onChange={(e) => setForm((f) => ({ ...f, target_scope: e.target.value }))}>
                <option value="workspace">Workspace</option>
                <option value="account">Account only</option>
              </select>
            </div>
            <div>
              <label className="label">Workspace Role</label>
              <select
                className="input-field"
                value={form.proposed_workspace_role_id || ""}
                onChange={(e) => setForm((f) => ({ ...f, proposed_workspace_role_id: e.target.value }))}
              >
                {["workspace_admin", "analyst", "business_viewer"].map((r) => (
                  <option key={r} value={r}>{r.replace(/_/g, " ")}</option>
                ))}
              </select>
            </div>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-primary" onClick={handleCreate} disabled={create.isPending}>
              {create.isPending ? "Sending…" : "Send Invite"}
            </button>
            <button type="button" className="btn btn-outline" onClick={() => setShowForm(false)}>Cancel</button>
          </div>
        </div>
      )}
      <AppTable columns={columns} rows={invites} rowKey={(inv) => inv.id} isLoading={isLoading} emptyText="No pending invites." />
    </div>
  );
}

/* ─── Groups Tab ─────────────────────────────────────────────────────── */
function GroupsTab() {
  const { data: groups = [], isLoading } = useGroups();
  const create = useCreateGroup();
  const [newGroupName, setNewGroupName] = useState("");
  const [expandedGroup, setExpandedGroup] = useState<string | null>(null);

  const addMember = useAddGroupMember(expandedGroup || "");
  const removeMember = useRemoveGroupMember(expandedGroup || "");
  const selected = groups.find((g) => g.id === expandedGroup) || null;

  const handleCreate = async () => {
    if (!newGroupName.trim()) return;
    await create.mutateAsync(newGroupName.trim());
    setNewGroupName("");
  };

  const columns: AppTableColumn<GroupOut>[] = [
    {
      key: "name",
      header: "Group",
      render: (g) => <span style={{ fontWeight: 500 }}>{g.name}</span>,
    },
    {
      key: "members",
      header: "Members",
      render: (g) => <span style={{ color: "var(--color-text-muted)" }}>{g.member_count}</span>,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      width: 120,
      render: (g) => (
        <button
          type="button"
          className="btn btn-outline btn-sm"
          onClick={(event) => {
            event.stopPropagation();
            setExpandedGroup(expandedGroup === g.id ? null : g.id);
          }}
        >
          {expandedGroup === g.id ? "Hide" : "Manage"}
        </button>
      ),
    },
  ];

  return (
    <div>
      <div style={{ display: "flex", gap: 8, marginBottom: 12, maxWidth: 420 }}>
        <input
          className="input-field"
          value={newGroupName}
          placeholder="New group name"
          onChange={(e) => setNewGroupName(e.target.value)}
        />
        <button type="button" className="btn btn-primary" onClick={handleCreate} disabled={!newGroupName.trim() || create.isPending}>
          {create.isPending ? "Creating…" : "Create Group"}
        </button>
      </div>
      <AppTable
        columns={columns}
        rows={groups}
        rowKey={(g) => g.id}
        isLoading={isLoading}
        emptyText="No groups yet."
        onRowClick={(g) => setExpandedGroup(expandedGroup === g.id ? null : g.id)}
      />
      {selected && (
        <div style={{ ...formPanel, marginTop: 16 }}>
          <div style={{ fontWeight: 600, marginBottom: 12 }}>{selected.name}</div>
          <GroupDetailsPanel
            group={selected}
            onAddMember={async (userId) => { await addMember.mutateAsync(userId); }}
            onRemoveMember={async (userId) => { await removeMember.mutateAsync(userId); }}
          />
        </div>
      )}
    </div>
  );
}

/* ─── Workspaces Tab ─────────────────────────────────────────────────── */
function WorkspacesTab() {
  const { data: workspaces = [], isLoading } = useWorkspacesAdmin();
  const navigate = useNavigate();

  const columns: AppTableColumn<WorkspaceAdminOut>[] = [
    {
      key: "name",
      header: "Workspace",
      render: (ws) => (
        <div>
          <div style={{ fontWeight: 500 }}>{ws.name}</div>
          <div style={{ fontSize: "0.74rem", color: "var(--color-text-muted)", marginTop: 2 }}>{ws.slug}</div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (ws) => <Chip label={ws.status} color={ws.status === "active" ? "var(--color-success)" : "var(--color-text-subtle)"} />,
    },
    {
      key: "members",
      header: "Members",
      render: (ws) => <span style={{ color: "var(--color-text-muted)" }}>{ws.member_count}</span>,
    },
  ];

  return (
    <AppTable
      columns={columns}
      rows={workspaces}
      rowKey={(ws) => ws.id}
      isLoading={isLoading}
      emptyText="No workspaces yet."
      onRowClick={(ws) => navigate(`/account/workspaces/${ws.id}/members`)}
    />
  );
}

/* ─── Audit Log Tab ──────────────────────────────────────────────────── */
function AuditLogTab() {
  const [filters, setFilters] = useState<{ action?: string; workspace_id?: string }>({});
  const { data: logs = [], isLoading } = useAuditLog({ ...filters, limit: 100 });

  const columns: AppTableColumn<AuditLogItem>[] = [
    {
      key: "time",
      header: "Time",
      width: 190,
      render: (log) => <span style={{ color: "var(--color-text-muted)" }}>{new Date(log.created_at).toLocaleString()}</span>,
    },
    {
      key: "action",
      header: "Action",
      render: (log) => <span style={{ fontWeight: 500 }}>{log.action}</span>,
    },
    {
      key: "target",
      header: "Target",
      render: (log) => <span style={{ color: "var(--color-text-muted)" }}>{log.target_type}</span>,
    },
    {
      key: "workspace",
      header: "Workspace",
      render: (log) => (
        <span style={{ color: "var(--color-text-muted)", fontFamily: "monospace", fontSize: "0.75rem" }}>
          {log.workspace_id ? `${log.workspace_id.slice(0, 8)}…` : "—"}
        </span>
      ),
    },
  ];

  return (
    <div>
      <div style={{ display: "flex", gap: 10, marginBottom: 12 }}>
        <input
          className="input-field"
          placeholder="Filter by action"
          style={{ maxWidth: 220 }}
          onChange={(e) => setFilters((f) => ({ ...f, action: e.target.value || undefined }))}
        />
        <input
          className="input-field"
          placeholder="Filter by workspace ID"
          style={{ maxWidth: 280 }}
          onChange={(e) => setFilters((f) => ({ ...f, workspace_id: e.target.value || undefined }))}
        />
      </div>
      <AppTable columns={columns} rows={logs} rowKey={(log) => log.id} isLoading={isLoading} emptyText="No audit events found." />
    </div>
  );
}

function AccountSidePanel({ section, onSelect }: { section: Section; onSelect: (section: Section) => void }) {
  const navigate = useNavigate();
  return (
    <nav className="app-sidebar glass">
      <div className="app-sidebar-header">
        <div className="app-sidebar-logo" onClick={() => navigate("/")} style={{ cursor: "pointer" }} title="Back to app">
          <CompassXLogo size={26} color="var(--color-primary, #1B6EF3)" />
          <div className="app-sidebar-logo-text-wrap">
            <span className="app-sidebar-logo-text">
              Compass<span style={{ color: "var(--color-primary, #1B6EF3)" }}>X</span>
            </span>
          </div>
        </div>
      </div>
      <div className="app-sidebar-section">
        {SIDE_ITEMS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`app-sidebar-link ${section === item.id ? "is-active" : ""}`}
            onClick={() => onSelect(item.id)}
          >
            <item.icon size={16} className="app-sidebar-link-icon" />
            <span className="app-sidebar-link-label">{item.label}</span>
          </button>
        ))}
      </div>
    </nav>
  );
}

export function AccountShell({ section, onSelectSection, children }: { section: Section; onSelectSection: (section: Section) => void; children: React.ReactNode }) {
  return (
    <div className="app-shell">
      <AccountSidePanel section={section} onSelect={onSelectSection} />
      <main className="app-main">{children}</main>
    </div>
  );
}

/* ─── Main Page ──────────────────────────────────────────────────────── */
export default function AccountConsolePage() {
  const { data: me, isLoading } = useMe();
  const [searchParams, setSearchParams] = useSearchParams();
  const [section, setSection] = useState<Section>(readSection(searchParams));
  const [identityTab, setIdentityTab] = useState<IdentityTab>("Users");
  const navigate = useNavigate();

  const selectSection = (nextSection: Section) => {
    setSection(nextSection);
    const next = new URLSearchParams(searchParams);
    next.delete("tab");
    if (nextSection === "identity") next.delete("section");
    else next.set("section", nextSection);
    setSearchParams(next, { replace: true });
  };

  const handleLogout = () => {
    clearSession();
    navigate("/login");
  };

  const isAccountAdmin = me?.account_role === "account_admin" || me?.is_account_admin;

  const sectionLabel = SIDE_ITEMS.find((item) => item.id === section)?.label || "Account Console";
  const topbar = (
    <header className="app-topbar">
      <div className="app-topbar-title">{sectionLabel}</div>
      <div className="app-topbar-actions">
        <button type="button" className="btn btn-outline" onClick={() => navigate("/")}>Back to app</button>
        <button type="button" className="btn btn-outline" onClick={handleLogout}>Log out</button>
      </div>
    </header>
  );

  if (isLoading) {
    return (
      <AccountShell section={section} onSelectSection={selectSection}>
        {topbar}
        <div className="app-content">
          <div className="account-record-page">
            <p className="page-subtitle">Loading console…</p>
          </div>
        </div>
      </AccountShell>
    );
  }

  if (me && !isAccountAdmin) {
    return (
      <AccountShell section={section} onSelectSection={selectSection}>
        {topbar}
        <div className="app-content">
          <div className="account-record-page">
            <div className="page-header">
              <div>
                <h1 className="page-title">Access restricted</h1>
                <p className="page-subtitle">Account Admin privileges are required to open the Account Console.</p>
              </div>
              <button type="button" className="btn btn-primary" onClick={() => navigate("/")}>Return to application</button>
            </div>
          </div>
        </div>
      </AccountShell>
    );
  }

  return (
    <AccountShell section={section} onSelectSection={selectSection}>
      {topbar}
      <div className="app-content">
        <div className="account-record-page">
            {section !== "settings" && (
              <div className="page-header">
                <div>
                  <h1 className="page-title">{sectionLabel}</h1>
                  <p className="page-subtitle">
                    {section === "identity" && "Manage users, groups, service principals, and invites."}
                    {section === "workspaces" && "Workspaces in this account."}
                    {section === "storage" && "Buckets and files on the account object store."}
                    {section === "audit" && "Recent account activity."}
                  </p>
                </div>
              </div>
            )}

            {section === "identity" && (
              <PageTabs
                tabs={IDENTITY_TABS.map((tab) => ({ value: tab, label: tab }))}
                value={identityTab}
                onChange={setIdentityTab}
              />
            )}

            {section === "identity" && identityTab === "Users" && <UsersTab />}
            {section === "identity" && identityTab === "Groups" && <GroupsTab />}
            {section === "identity" && identityTab === "Service Principals" && <ServicePrincipalsTab />}
            {section === "identity" && identityTab === "Invites" && <InvitesTab />}
            {section === "workspaces" && <WorkspacesTab />}
            {section === "storage" && <StorageSection />}
            {section === "audit" && <AuditLogTab />}
            {section === "settings" && <AccountSettingsPage embedded />}
        </div>
      </div>
    </AccountShell>
  );
}
