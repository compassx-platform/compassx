import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { AppTable, type AppTableColumn } from "@/components/common/AppTable";
import { clearSession } from "@/lib/auth";
import { assignWorkspacePrincipal, useUser, useWorkspacesAdmin, type UserDetail, type UserGroupDetail, type UserWorkspaceDetail } from "@/lib/userManagerApi";
import { AccountShell, type Section } from "./AccountConsolePage";

function formatWhen(value: string | null) {
  return value ? new Date(value).toLocaleString() : "Never";
}

function labelize(value: string | null | undefined) {
  if (!value) return "—";
  return value.replace(/_/g, " ");
}

export default function AccountUserPage() {
  const { userId = "" } = useParams();
  const navigate = useNavigate();
  const { data, isLoading, error } = useUser(userId || null);
  const title = data?.display_name || data?.email || "User";

  const openSection = (section: Section) => {
    if (section === "identity") navigate("/account");
    else navigate(`/account?section=${section}`);
  };

  const workspaceColumns: AppTableColumn<UserWorkspaceDetail>[] = [
    {
      key: "name",
      header: "Workspace",
      render: (ws) => (
        <div>
          <div style={{ fontWeight: 500 }}>{ws.name || "Unknown workspace"}</div>
          <div style={{ fontSize: "0.74rem", color: "var(--color-text-muted)", marginTop: 2 }}>{ws.slug || ws.workspace_id}</div>
        </div>
      ),
    },
    {
      key: "role",
      header: "Role",
      render: (ws) => <span>{labelize(ws.role_id)}</span>,
    },
    {
      key: "status",
      header: "Status",
      render: (ws) => <span style={{ color: "var(--color-text-muted)" }}>{labelize(ws.status)}</span>,
    },
    {
      key: "default",
      header: "Default",
      render: (ws) => <span style={{ color: "var(--color-text-muted)" }}>{ws.is_default ? "Yes" : "No"}</span>,
    },
    {
      key: "granted",
      header: "Granted",
      render: (ws) => <span style={{ color: "var(--color-text-muted)" }}>{formatWhen(ws.granted_at)}</span>,
    },
  ];

  const groupColumns: AppTableColumn<UserGroupDetail>[] = [
    { key: "name", header: "Group", render: (group) => <span style={{ fontWeight: 500 }}>{group.name}</span> },
  ];

  return (
    <AccountShell section="identity" onSelectSection={openSection}>
      <header className="app-topbar">
        <nav className="dbx-header-breadcrumbs" aria-label="Breadcrumb" style={{ margin: 0 }}>
          <button type="button" className="dbx-breadcrumb-item" onClick={() => navigate("/account")}>Identity</button>
          <span className="dbx-breadcrumb-sep">/</span>
          <button type="button" className="dbx-breadcrumb-item" onClick={() => navigate("/account")}>Users</button>
          <span className="dbx-breadcrumb-sep">/</span>
          <span className="dbx-breadcrumb-current">{title}</span>
        </nav>
        <div className="app-topbar-actions">
          <button type="button" className="btn btn-outline" onClick={() => navigate("/")}>Back to app</button>
          <button
            type="button"
            className="btn btn-outline"
            onClick={() => {
              clearSession();
              navigate("/login");
            }}
          >
            Log out
          </button>
        </div>
      </header>
      <div className="app-content">
        <div className="account-record-page">
          <div className="page-header">
            <div>
              <h1 className="page-title">{title}</h1>
              <p className="page-subtitle">Account identity, workspaces, and groups for this user.</p>
            </div>
          </div>
          {isLoading && <p className="page-subtitle">Loading user…</p>}
          {error && <p className="page-subtitle">Could not load this user.</p>}
          {data && <UserRecord user={data} workspaceColumns={workspaceColumns} groupColumns={groupColumns} />}
        </div>
      </div>
    </AccountShell>
  );
}

function UserRecord({
  user,
  workspaceColumns,
  groupColumns,
}: {
  user: UserDetail;
  workspaceColumns: AppTableColumn<UserWorkspaceDetail>[];
  groupColumns: AppTableColumn<UserGroupDetail>[];
}) {
  const facts = [
    ["Email", user.email],
    ["Status", labelize(user.status)],
    ["Account role", labelize(user.account_role)],
    ["Sign-in", user.auth_provider === "sso" ? "Single sign-on" : "Password"],
    ["Created", formatWhen(user.created_at)],
    ["Last login", formatWhen(user.last_login_at)],
  ];

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 12, marginBottom: 20 }}>
        {facts.map(([label, value]) => (
          <div key={label}>
            <div style={{ fontSize: "0.72rem", color: "var(--color-text-muted)", marginBottom: 2 }}>{label}</div>
            <div style={{ fontSize: "0.88rem" }}>{value}</div>
          </div>
        ))}
      </div>
      <WorkspaceAccess user={user} columns={workspaceColumns} />
      <h2 className="page-title" style={{ fontSize: "1rem", margin: "20px 0 8px" }}>Groups</h2>
      <AppTable columns={groupColumns} rows={user.groups} rowKey={(group) => group.id} emptyText="This user is not in any group." />
    </div>
  );
}

const WORKSPACE_ROLES = [
  { id: "workspace_admin", label: "Admin", hint: "Can manage this workspace, including who belongs here." },
  { id: "analyst", label: "Analyst", hint: "Can build and run work in this workspace." },
  { id: "business_viewer", label: "Viewer", hint: "Can view dashboards and published work." },
];

function WorkspaceAccess({ user, columns }: { user: UserDetail; columns: AppTableColumn<UserWorkspaceDetail>[] }) {
  const queryClient = useQueryClient();
  const { data: workspaces = [] } = useWorkspacesAdmin();
  const [open, setOpen] = useState(false);
  const [workspaceId, setWorkspaceId] = useState("");
  const [roleId, setRoleId] = useState("analyst");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const available = workspaces.filter((workspace) => !user.workspaces.some((item) => item.workspace_id === workspace.id));
  const role = WORKSPACE_ROLES.find((item) => item.id === roleId) || WORKSPACE_ROLES[1];

  const add = async () => {
    const target = workspaceId || available[0]?.id;
    if (!target) return;
    setPending(true);
    setError(null);
    try {
      await assignWorkspacePrincipal(target, { principal_id: user.id, principal_type: "user", role_id: roleId });
      await queryClient.invalidateQueries({ queryKey: ["um-user", user.id] });
      await queryClient.invalidateQueries({ queryKey: ["um-ws-members", target] });
      await queryClient.invalidateQueries({ queryKey: ["um-workspaces-admin"] });
      setOpen(false);
      setWorkspaceId("");
    } catch (err: unknown) {
      const detail = typeof err === "object" && err && "response" in err
        ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
        : null;
      setError(detail || "Could not add this person to the workspace.");
    } finally {
      setPending(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 8 }}>
        <h2 className="page-title" style={{ fontSize: "1rem", margin: 0 }}>Workspaces</h2>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => setOpen(true)}>
          Add to a workspace
        </button>
      </div>
      {open && (
        <div className="catalog-modal-overlay" onClick={() => setOpen(false)}>
          <div
            className="catalog-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="add-workspace-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="catalog-modal-header">
              <h3 id="add-workspace-title">Add to a workspace</h3>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => setOpen(false)}>Close</button>
            </div>
            {available.length === 0 ? (
              <p className="page-subtitle" style={{ margin: 0 }}>This person is already in every workspace.</p>
            ) : (
              <>
                <p className="page-subtitle" style={{ margin: 0 }}>Pick where {user.display_name || user.email} should work, and what they can do there.</p>
                <label className="account-field" style={{ marginTop: 0 }}>
                  <span className="account-field-label">Workspace</span>
                  <select className="form-input" value={workspaceId || available[0].id} onChange={(event) => setWorkspaceId(event.target.value)}>
                    {available.map((workspace) => <option key={workspace.id} value={workspace.id}>{workspace.name}</option>)}
                  </select>
                </label>
                <label className="account-field">
                  <span className="account-field-label">What can they do there?</span>
                  <select className="form-input" value={roleId} onChange={(event) => setRoleId(event.target.value)}>
                    {WORKSPACE_ROLES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                  </select>
                </label>
                <p className="page-subtitle" style={{ margin: 0 }}>{role.hint}</p>
                {error && <p className="page-subtitle" style={{ margin: 0, color: "var(--color-danger)" }}>{error}</p>}
                <div className="catalog-modal-footer">
                  <button type="button" className="btn btn-outline" onClick={() => setOpen(false)}>Cancel</button>
                  <button type="button" className="btn btn-primary" disabled={pending} onClick={add}>{pending ? "Adding…" : "Add"}</button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
      <AppTable columns={columns} rows={user.workspaces} rowKey={(ws) => ws.workspace_id} emptyText="This user is not in any workspace." />
    </>
  );
}
