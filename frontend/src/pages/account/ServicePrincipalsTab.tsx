import React, { useState } from "react";
import { AppTable, type AppTableColumn } from "@/components/common/AppTable";
import { PageTabs } from "@/components/common/PageTabs";
import {
  useServicePrincipals,
  useCreateServicePrincipal,
  useUpdateServicePrincipal,
  useDeleteServicePrincipal,
  useServicePrincipalSecrets,
  useGenerateSPSecret,
  useRevokeSPSecret,
  type ServicePrincipalOut,
  type SecretGenerateOut,
  type SecretMetadataOut,
} from "../../lib/userManagerApi";

export const ServicePrincipalsTab: React.FC = () => {
  const { data: sps = [], isLoading } = useServicePrincipals();
  const createSp = useCreateServicePrincipal();
  const updateSp = useUpdateServicePrincipal();
  const deleteSp = useDeleteServicePrincipal();

  const [search, setSearch] = useState("");
  const [showAddForm, setShowAddForm] = useState(false);
  const [newDisplayName, setNewDisplayName] = useState("");
  const [expandedSpId, setExpandedSpId] = useState<string | null>(null);

  const filteredSps = sps.filter((sp) =>
    sp.display_name.toLowerCase().includes(search.toLowerCase()) ||
    sp.application_id.toLowerCase().includes(search.toLowerCase())
  );

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newDisplayName.trim()) return;
    await createSp.mutateAsync(newDisplayName.trim());
    setNewDisplayName("");
    setShowAddForm(false);
  };

  if (isLoading) {
    return <div style={{ textAlign: "center", padding: 32, color: "var(--color-text-muted)" }}>Loading service principals…</div>;
  }

  const columns: AppTableColumn<ServicePrincipalOut>[] = [
    {
      key: "name",
      header: "Service Principal",
      render: (sp) => (
        <div>
          <div style={{ fontWeight: 500 }}>{sp.display_name}</div>
          <div style={{ fontSize: "0.74rem", color: "var(--color-text-muted)", marginTop: 2, fontFamily: "monospace" }}>
            {sp.application_id}
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (sp) => (
        <span style={{ color: sp.is_active ? "var(--color-success)" : "var(--color-text-muted)", fontSize: "0.75rem", fontWeight: 600, letterSpacing: "0.03em", textTransform: "uppercase" }}>
          {sp.is_active ? "Active" : "Inactive"}
        </span>
      ),
    },
    {
      key: "secrets",
      header: "Secrets",
      render: (sp) => <span style={{ color: "var(--color-text-muted)" }}>{sp.secret_count}</span>,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      width: 160,
      render: (sp) => (
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={(event) => { event.stopPropagation(); navigator.clipboard.writeText(sp.application_id); }}>
            Copy ID
          </button>
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={(event) => {
              event.stopPropagation();
              setExpandedSpId(expandedSpId === sp.id ? null : sp.id);
            }}
          >
            {expandedSpId === sp.id ? "Hide" : "Manage"}
          </button>
        </div>
      ),
    },
  ];

  const selected = filteredSps.find((sp) => sp.id === expandedSpId) || null;

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, marginBottom: 12 }}>
        <div className="search-bar-wrapper">
          <input
            className="search-input"
            placeholder="Search service principals"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setShowAddForm((s) => !s)}>
          Add service principal
        </button>
      </div>

      {showAddForm && (
        <div style={{ border: "1px solid var(--color-border)", borderRadius: "var(--radius)", padding: 16, marginBottom: 16, background: "var(--color-surface)" }}>
          <form onSubmit={handleCreate} style={{ display: "flex", gap: 12, alignItems: "center" }}>
            <input
              className="input-field"
              placeholder="Display name"
              value={newDisplayName}
              onChange={(e) => setNewDisplayName(e.target.value)}
              style={{ flex: 1 }}
              required
            />
            <button className="btn btn-primary" type="submit" disabled={createSp.isPending}>
              {createSp.isPending ? "Creating…" : "Create"}
            </button>
            <button className="btn btn-outline" type="button" onClick={() => setShowAddForm(false)}>
              Cancel
            </button>
          </form>
        </div>
      )}

      <AppTable
        columns={columns}
        rows={filteredSps}
        rowKey={(sp) => sp.id}
        emptyText="No service principals found."
        onRowClick={(sp) => setExpandedSpId(expandedSpId === sp.id ? null : sp.id)}
      />

      {selected && (
        <div style={{ marginTop: 16, border: "1px solid var(--color-border)", borderRadius: "var(--radius)", padding: 16, background: "var(--color-surface)" }}>
          <div style={{ fontWeight: 600, marginBottom: 12 }}>{selected.display_name}</div>
          <ServicePrincipalDetailView
            sp={selected}
            onDelete={async () => {
              if (window.confirm(`Delete service principal "${selected.display_name}"?`)) {
                await deleteSp.mutateAsync(selected.id);
                setExpandedSpId(null);
              }
            }}
            onToggleActive={async () => {
              await updateSp.mutateAsync({ spId: selected.id, payload: { is_active: !selected.is_active } });
            }}
          />
        </div>
      )}
    </div>
  );
};

/* ─── Detail View (Sub-tabs: Configurations + Secrets) ────────────────────────── */

interface DetailViewProps {
  sp: ServicePrincipalOut;
  onDelete: () => Promise<void>;
  onToggleActive: () => Promise<void>;
}

const ServicePrincipalDetailView: React.FC<DetailViewProps> = ({ sp, onDelete, onToggleActive }) => {
  const [subTab, setSubTab] = useState<"Configurations" | "Secrets">("Configurations");
  const { data: secrets = [], isLoading: loadingSecrets } = useServicePrincipalSecrets(sp.id);
  const generateSecret = useGenerateSPSecret(sp.id);
  const revokeSecret = useRevokeSPSecret(sp.id);

  const [generatedResult, setGeneratedResult] = useState<SecretGenerateOut | null>(null);
  const [expiryDays, setExpiryDays] = useState(90);

  const handleGenerateSecret = async () => {
    const res = await generateSecret.mutateAsync(expiryDays);
    setGeneratedResult(res);
  };

  const secretColumns: AppTableColumn<SecretMetadataOut>[] = [
    {
      key: "prefix",
      header: "Secret",
      render: (sec) => <code style={{ fontSize: 13 }}>{sec.secret_prefix}</code>,
    },
    {
      key: "created",
      header: "Created",
      render: (sec) => <span style={{ color: "var(--color-text-muted)" }}>{new Date(sec.created_at).toLocaleDateString()}</span>,
    },
    {
      key: "expires",
      header: "Expires",
      render: (sec) => (
        <span style={{ color: "var(--color-text-muted)" }}>
          {sec.expires_at ? new Date(sec.expires_at).toLocaleDateString() : "Never"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "",
      align: "right",
      width: 100,
      render: (sec) => (
        <button
          type="button"
          className="btn btn-danger btn-sm"
          onClick={() => revokeSecret.mutate(sec.id)}
          disabled={revokeSecret.isPending}
        >
          Revoke
        </button>
      ),
    },
  ];

  return (
    <div>
      <PageTabs
        tabs={[{ value: "Configurations" }, { value: "Secrets" }] as const}
        value={subTab}
        onChange={setSubTab}
      />

      {/* Sub-tab: Configurations */}
      {subTab === "Configurations" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div>
            <label className="label" style={{ fontSize: 12 }}>Application ID</label>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 4 }}>
              <input className="input-field" readOnly value={sp.application_id} style={{ maxWidth: 380 }} />
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => navigator.clipboard.writeText(sp.application_id)}
              >
                Copy ID
              </button>
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: 13 }}>
              <input type="checkbox" checked={sp.is_active} onChange={onToggleActive} />
              Active
            </label>
          </div>

          <div style={{ paddingTop: 8 }}>
            <button type="button" className="btn btn-danger btn-sm" onClick={onDelete}>
              Delete Service Principal
            </button>
          </div>
        </div>
      )}

      {/* Sub-tab: Secrets */}
      {subTab === "Secrets" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 13, color: "var(--color-text-muted)" }}>
              OAuth credentials for authenticating automated pipelines and background workers.
            </span>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <select
                className="input-field"
                value={expiryDays}
                onChange={(e) => setExpiryDays(Number(e.target.value))}
                style={{ fontSize: 12, padding: "4px 8px" }}
              >
                <option value={30}>Expires in 30 days</option>
                <option value={90}>Expires in 90 days</option>
                <option value={365}>Expires in 1 year</option>
                <option value={0}>Never expires</option>
              </select>
              <button type="button" className="btn btn-primary btn-sm" onClick={handleGenerateSecret} disabled={generateSecret.isPending}>
                {generateSecret.isPending ? "Generating…" : "Generate Secret"}
              </button>
            </div>
          </div>

          {/* Newly Generated Secret Alert */}
          {generatedResult && (
            <div
              style={{
                background: "rgba(34, 197, 94, 0.08)",
                border: "1px solid rgba(34, 197, 94, 0.3)",
                borderRadius: "var(--radius)",
                padding: "16px 20px",
              }}
            >
              <div style={{ color: "var(--color-success, #22C55E)", fontWeight: 700, fontSize: 13, marginBottom: 4 }}>
                Secret Generated Successfully
              </div>
              <div style={{ fontSize: 12, color: "var(--color-text-muted)", marginBottom: 12 }}>
                Please copy this secret now. You will not be able to see it again.
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <input
                  className="input-field"
                  readOnly
                  value={generatedResult.client_secret}
                  style={{ flex: 1, fontFamily: "monospace", fontSize: 12 }}
                />
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => navigator.clipboard.writeText(generatedResult.client_secret)}
                >
                  Copy Secret
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => setGeneratedResult(null)}
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}

          {/* Active Secrets Table */}
          <AppTable
            columns={secretColumns}
            rows={secrets}
            rowKey={(sec) => sec.id}
            isLoading={loadingSecrets}
            emptyText="No active secrets for this service principal."
          />
        </div>
      )}
    </div>
  );
};
