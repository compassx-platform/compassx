import React, { useState, useEffect } from "react";
import {
  X,
  Search,
  CheckCircle2,
  XCircle,
  Loader2,
  ChevronRight,
  ChevronLeft,
  Server,
  Key,
  Zap,
  Link2,
  Webhook,
} from "lucide-react";
import {
  useConnectionProviders,
  useCreateCatalogConnection,
  useTestConnection,
  extractErrorMessage,
  type ProviderMetadata,
} from "@/modules/agents/hooks/useCatalogConnections";
import { useToast } from "@/lib/toast";
import { PROVIDER_MARKS } from "@/modules/agents/components/providerMarks";

interface CreateConnectionWizardProps {
  isOpen: boolean;
  onClose: () => void;
  initialProvider?: string | null;
  defaultCatalog?: string;
  defaultSchema?: string;
}

export function ProviderLogo({ typeId, size = 24 }: { typeId: string; size?: number }) {
  const mark = PROVIDER_MARKS[typeId];
  if (mark) {
    return (
      <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" style={{ flexShrink: 0, display: "block" }}>
        <path fill={mark.color} d={mark.d} />
      </svg>
    );
  }
  const Icon = typeId === "rest_api" ? Link2 : Webhook;
  return <Icon size={size} strokeWidth={1.75} color="var(--color-text-muted)" style={{ flexShrink: 0 }} />;
}

export function CreateConnectionWizard({
  isOpen,
  onClose,
  initialProvider,
  defaultCatalog = "main",
  defaultSchema = "default",
}: CreateConnectionWizardProps) {
  const toast = useToast();
  const { data: providers = [], isLoading: isLoadingProviders } = useConnectionProviders();
  const createConn = useCreateCatalogConnection();
  const testConn = useTestConnection();

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [selectedProvider, setSelectedProvider] = useState<ProviderMetadata | null>(null);

  // Filter state for Step 1
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // Step 2 state: Identity & Catalog location
  const [catalogName, setCatalogName] = useState<string>(defaultCatalog);
  const [schemaName, setSchemaName] = useState<string>(defaultSchema);
  const [connName, setConnName] = useState<string>("");
  const [description, setDescription] = useState<string>("");

  // Step 3 state: Dynamic Config & Auth values
  const [configValues, setConfigValues] = useState<Record<string, any>>({});
  const [authValues, setAuthValues] = useState<Record<string, any>>({});

  // Step 4 state: Live Test outcome
  const [testResult, setTestResult] = useState<{
    tested: boolean;
    success: boolean;
    message: string;
    latency_ms: number;
  } | null>(null);

  // Pre-select provider if passed via props
  useEffect(() => {
    if (initialProvider && providers.length > 0) {
      const match = providers.find((p) => p.type_id === initialProvider);
      if (match) {
        handleSelectProvider(match);
      }
    }
  }, [initialProvider, providers]);

  function handleSelectProvider(provider: ProviderMetadata) {
    setSelectedProvider(provider);
    // Initialize default config fields
    const initialCfg: Record<string, any> = {};
    provider.config_fields.forEach((f) => {
      if (f.default !== undefined) initialCfg[f.name] = f.default;
    });
    setConfigValues(initialCfg);

    // Initialize default auth fields
    const initialAuth: Record<string, any> = {};
    provider.auth_fields.forEach((f) => {
      if (f.default !== undefined) initialAuth[f.name] = f.default;
    });
    setAuthValues(initialAuth);

    setTestResult(null);
    setStep(2);
  }

  function handleRunLiveTest() {
    if (!selectedProvider) return;
    setTestResult(null);
    testConn.mutate(
      {
        connector_type: selectedProvider.type_id,
        config: configValues,
        auth_config: authValues,
      },
      {
        onSuccess: (data) => {
          setTestResult({
            tested: true,
            success: data.success,
            message: data.message,
            latency_ms: data.latency_ms,
          });
          if (data.success) {
            toast.success(`Connection test passed (${data.latency_ms}ms)`);
          } else {
            toast.error(data.message);
          }
        },
        onError: (err: any) => {
          const errMsg = extractErrorMessage(err, "Failed to reach server");
          setTestResult({
            tested: true,
            success: false,
            message: errMsg,
            latency_ms: 0,
          });
          toast.error(errMsg);
        },
      }
    );
  }

  async function handleFinishCreate() {
    if (!selectedProvider) return;
    if (!connName.trim()) {
      toast.error("Connection name is required.");
      return;
    }

    try {
      await createConn.mutateAsync({
        catalog: catalogName.trim() || "main",
        schema: schemaName.trim() || "default",
        name: connName.trim(),
        connector_type: selectedProvider.type_id,
        category: selectedProvider.category,
        description: description.trim() || undefined,
        config: configValues,
        auth_config: authValues,
        status: "active",
      });

      toast.success(`Catalog Connection "${connName}" created successfully!`);
      onClose();
    } catch (err: any) {
      toast.error(extractErrorMessage(err, "Failed to save connection"));
    }
  }

  if (!isOpen) return null;

  const filteredProviders = providers.filter((p) => {
    const matchesCat = categoryFilter === "all" || p.category === categoryFilter;
    const matchesSearch =
      !searchQuery.trim() ||
      p.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      p.description.toLowerCase().includes(searchQuery.toLowerCase());
    return matchesCat && matchesSearch;
  });

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        backgroundColor: "rgba(0, 0, 0, 0.5)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 1100,
        backdropFilter: "blur(3px)",
      }}
    >
      <div
        style={{
          backgroundColor: "var(--color-bg-surface, #ffffff)",
          color: "var(--color-text-primary, #1e293b)",
          width: "100%",
          maxWidth: 680,
          maxHeight: "90vh",
          display: "flex",
          flexDirection: "column",
          borderRadius: 10,
          boxShadow: "0 20px 40px rgba(0, 0, 0, 0.2)",
          border: "1px solid var(--color-border, #e2e8f0)",
          overflow: "hidden",
        }}
      >
        {/* Header with Step Indicator */}
        <div
          style={{
            padding: "16px 24px",
            borderBottom: "1px solid var(--color-border, #e2e8f0)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            background: "var(--color-bg-subtle, #f8fafc)",
          }}
        >
          <div>
            <h2 style={{ margin: 0, fontSize: "1.15rem", fontWeight: 600 }}>Create Catalog Connection</h2>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 6, fontSize: "0.8rem", color: "var(--color-text-muted, #64748b)" }}>
              <span style={{ color: step >= 1 ? "var(--color-primary, #2563eb)" : undefined, fontWeight: step === 1 ? 600 : 400 }}>1. Provider</span>
              <ChevronRight size={12} />
              <span style={{ color: step >= 2 ? "var(--color-primary, #2563eb)" : undefined, fontWeight: step === 2 ? 600 : 400 }}>2. Catalog & Name</span>
              <ChevronRight size={12} />
              <span style={{ color: step >= 3 ? "var(--color-primary, #2563eb)" : undefined, fontWeight: step === 3 ? 600 : 400 }}>3. Configuration</span>
              <ChevronRight size={12} />
              <span style={{ color: step >= 4 ? "var(--color-primary, #2563eb)" : undefined, fontWeight: step === 4 ? 600 : 400 }}>4. Test & Save</span>
            </div>
          </div>
          <button type="button" className="ghost-icon-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        {/* Modal Body */}
        <div style={{ flex: 1, overflowY: "auto", padding: "20px 24px" }}>
          {/* ── STEP 1: Select Provider ── */}
          {step === 1 && (
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 16 }}>
                <div className="search-bar-wrapper" style={{ flex: 1 }}>
                  <Search size={14} className="search-icon" />
                  <input
                    className="search-input"
                    placeholder="Search databases, APIs, Loki..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    autoFocus
                  />
                </div>
                <div style={{ display: "flex", gap: 6 }}>
                  {["all", "database", "api", "observability"].map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setCategoryFilter(cat)}
                      style={{
                        padding: "6px 12px",
                        borderRadius: 6,
                        border: "1px solid",
                        fontSize: "0.8rem",
                        cursor: "pointer",
                        borderColor: categoryFilter === cat ? "var(--color-primary, #2563eb)" : "var(--color-border, #e2e8f0)",
                        background: categoryFilter === cat ? "var(--color-primary-light, #eff6ff)" : "transparent",
                        color: categoryFilter === cat ? "var(--color-primary, #2563eb)" : "inherit",
                        fontWeight: categoryFilter === cat ? 600 : 400,
                      }}
                    >
                      {cat === "all" ? "All" : cat === "database" ? "Databases" : cat === "api" ? "REST APIs" : "Observability"}
                    </button>
                  ))}
                </div>
              </div>

              {isLoadingProviders ? (
                <div style={{ display: "flex", alignItems: "center", justifyContent: "center", padding: 40 }}>
                  <Loader2 className="spin" size={24} />
                </div>
              ) : (
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", gap: 12 }}>
                  {filteredProviders.map((p) => (
                    <div
                      key={p.type_id}
                      onClick={() => handleSelectProvider(p)}
                      style={{
                        padding: "14px 16px",
                        borderRadius: 8,
                        border: "1px solid var(--color-border, #e2e8f0)",
                        cursor: "pointer",
                        display: "flex",
                        alignItems: "flex-start",
                        gap: 12,
                        transition: "all 0.15s ease",
                        background: "var(--color-bg-surface, #ffffff)",
                      }}
                      onMouseEnter={(e) => {
                        e.currentTarget.style.borderColor = "var(--color-primary, #2563eb)";
                        e.currentTarget.style.boxShadow = "0 4px 12px rgba(37,99,235,0.08)";
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.borderColor = "var(--color-border, #e2e8f0)";
                        e.currentTarget.style.boxShadow = "none";
                      }}
                    >
                      <ProviderLogo typeId={p.type_id} size={32} />
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <span style={{ fontWeight: 600, fontSize: "0.92rem" }}>{p.name}</span>
                          {p.is_popular && (
                            <span
                              style={{
                                fontSize: "0.65rem",
                                padding: "1px 5px",
                                borderRadius: 4,
                                background: "#FEF3C7",
                                color: "#92400E",
                                fontWeight: 600,
                              }}
                            >
                              POPULAR
                            </span>
                          )}
                        </div>
                        <p style={{ margin: "4px 0 0", fontSize: "0.78rem", color: "var(--color-text-muted, #64748b)", lineHeight: 1.35 }}>
                          {p.description}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ── STEP 2: Catalog, Schema & Connection Name ── */}
          {step === 2 && selectedProvider && (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 12, padding: "10px 14px", background: "var(--color-bg-subtle, #f8fafc)", borderRadius: 8, border: "1px solid var(--color-border, #e2e8f0)" }}>
                <ProviderLogo typeId={selectedProvider.type_id} size={28} />
                <div>
                  <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>{selectedProvider.name}</div>
                  <div style={{ fontSize: "0.75rem", color: "var(--color-text-muted)" }}>Category: {selectedProvider.category.toUpperCase()}</div>
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
                <div className="form-group">
                  <label className="form-label">Destination Catalog</label>
                  <input className="form-input" value={catalogName} onChange={(e) => setCatalogName(e.target.value)} required />
                </div>
                <div className="form-group">
                  <label className="form-label">Destination Schema</label>
                  <input className="form-input" value={schemaName} onChange={(e) => setSchemaName(e.target.value)} required />
                </div>
              </div>

              <div className="form-group">
                <label className="form-label">
                  Connection Identifier <span style={{ color: "var(--color-danger, #ef4444)" }}>*</span>
                </label>
                <input
                  className="form-input"
                  placeholder="e.g. pg_analytics, loki_prod, stripe_api"
                  value={connName}
                  onChange={(e) => setConnName(e.target.value)}
                  autoFocus
                  required
                />
                <p style={{ margin: "4px 0 0", fontSize: "0.75rem", color: "var(--color-text-muted)" }}>
                  Fully Qualified Name: <code>{catalogName || "catalog"}.{schemaName || "schema"}.{connName || "name"}</code>
                </p>
              </div>

              <div className="form-group">
                <label className="form-label">Description</label>
                <textarea
                  className="form-input"
                  rows={2}
                  placeholder="Optional notes or purpose of this connection"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </div>
            </div>
          )}

          {/* ── STEP 3: Connection Configuration & Auth Fields ── */}
          {step === 3 && selectedProvider && (
            <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
              {/* Configuration Section */}
              <div>
                <h4 style={{ margin: "0 0 12px", fontSize: "0.9rem", fontWeight: 600, display: "flex", alignItems: "center", gap: 6 }}>
                  <Server size={14} /> Connection Settings
                </h4>
                <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                  {selectedProvider.config_fields.map((f) => (
                    <div key={f.name} className="form-group">
                      <label className="form-label">
                        {f.label} {f.required && <span style={{ color: "var(--color-danger, #ef4444)" }}>*</span>}
                      </label>
                      {f.type === "textarea" ? (
                        <textarea
                          className="form-input"
                          rows={3}
                          placeholder={f.placeholder}
                          value={configValues[f.name] || ""}
                          onChange={(e) => setConfigValues({ ...configValues, [f.name]: e.target.value })}
                        />
                      ) : f.type === "select" ? (
                        <select
                          className="form-input"
                          value={configValues[f.name] || ""}
                          onChange={(e) => setConfigValues({ ...configValues, [f.name]: e.target.value })}
                        >
                          {(f.options || []).map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      ) : f.type === "boolean" ? (
                        <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: "0.85rem" }}>
                          <input
                            type="checkbox"
                            checked={Boolean(configValues[f.name])}
                            onChange={(e) => setConfigValues({ ...configValues, [f.name]: e.target.checked })}
                          />
                          {f.help_text || f.label}
                        </label>
                      ) : (
                        <input
                          type={f.type === "number" ? "number" : "text"}
                          className="form-input"
                          placeholder={f.placeholder}
                          value={configValues[f.name] ?? ""}
                          onChange={(e) => setConfigValues({ ...configValues, [f.name]: f.type === "number" ? Number(e.target.value) : e.target.value })}
                          required={f.required}
                        />
                      )}
                      {f.help_text && f.type !== "boolean" && (
                        <p style={{ margin: "4px 0 0", fontSize: "0.75rem", color: "var(--color-text-muted)" }}>
                          {f.help_text}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              {/* Authentication Section */}
              {selectedProvider.auth_fields.length > 0 && (
                <div style={{ paddingTop: 14, borderTop: "1px solid var(--color-border, #e2e8f0)" }}>
                  <h4 style={{ margin: "0 0 12px", fontSize: "0.9rem", fontWeight: 600, display: "flex", alignItems: "center", gap: 6 }}>
                    <Key size={14} /> Authentication & Secrets <span style={{ fontSize: "0.75rem", fontWeight: 400, color: "#10B981" }}>(Encrypted at Rest)</span>
                  </h4>
                  <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                    {selectedProvider.auth_fields.map((f) => (
                      <div key={f.name} className="form-group">
                        <label className="form-label">
                          {f.label} {f.required && <span style={{ color: "var(--color-danger, #ef4444)" }}>*</span>}
                        </label>
                        {f.type === "select" ? (
                          <select
                            className="form-input"
                            value={authValues[f.name] || ""}
                            onChange={(e) => setAuthValues({ ...authValues, [f.name]: e.target.value })}
                          >
                            {(f.options || []).map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        ) : f.type === "textarea" ? (
                          <textarea
                            className="form-input"
                            rows={3}
                            placeholder={f.placeholder}
                            value={authValues[f.name] || ""}
                            onChange={(e) => setAuthValues({ ...authValues, [f.name]: e.target.value })}
                          />
                        ) : (
                          <input
                            type={f.type === "password" ? "password" : "text"}
                            className="form-input"
                            placeholder={f.placeholder}
                            value={authValues[f.name] || ""}
                            onChange={(e) => setAuthValues({ ...authValues, [f.name]: e.target.value })}
                            required={f.required}
                          />
                        )}
                        {f.help_text && (
                          <p style={{ margin: "4px 0 0", fontSize: "0.75rem", color: "var(--color-text-muted)" }}>
                            {f.help_text}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* ── STEP 4: Live Test & Summary ── */}
          {step === 4 && selectedProvider && (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <div style={{ padding: 14, borderRadius: 8, background: "var(--color-bg-subtle, #f8fafc)", border: "1px solid var(--color-border, #e2e8f0)" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
                  <ProviderLogo typeId={selectedProvider.type_id} size={28} />
                  <div>
                    <b style={{ fontSize: "0.95rem" }}>{catalogName}.{schemaName}.{connName}</b>
                    <div style={{ fontSize: "0.78rem", color: "var(--color-text-muted)" }}>{selectedProvider.name} • {selectedProvider.category}</div>
                  </div>
                </div>
                {description && <div style={{ fontSize: "0.8rem", color: "var(--color-text-muted)", marginTop: 4 }}>{description}</div>}
              </div>

              {/* Test Action Card */}
              <div style={{ padding: 16, borderRadius: 8, border: "1px solid var(--color-border, #e2e8f0)", background: "#ffffff" }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>Test Connectivity</div>
                    <div style={{ fontSize: "0.78rem", color: "var(--color-text-muted)" }}>Validate network access and credentials before saving</div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={handleRunLiveTest}
                    disabled={testConn.isPending}
                    style={{ display: "flex", alignItems: "center", gap: 6 }}
                  >
                    {testConn.isPending ? <Loader2 size={14} className="spin" /> : <Zap size={14} color="#F59E0B" />}
                    {testConn.isPending ? "Testing..." : "Test Connection"}
                  </button>
                </div>

                {testResult && (
                  <div
                    style={{
                      padding: "10px 14px",
                      borderRadius: 6,
                      fontSize: "0.82rem",
                      display: "flex",
                      alignItems: "center",
                      gap: 8,
                      background: testResult.success ? "#E8F5E9" : "#FFEBEE",
                      color: testResult.success ? "#2E7D32" : "#C62828",
                      border: `1px solid ${testResult.success ? "#A5D6A7" : "#FFCDD2"}`,
                    }}
                  >
                    {testResult.success ? <CheckCircle2 size={16} /> : <XCircle size={16} />}
                    <span style={{ flex: 1 }}>{testResult.message}</span>
                    {testResult.latency_ms > 0 && <span>({testResult.latency_ms}ms)</span>}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Footer Controls */}
        <div
          style={{
            padding: "14px 24px",
            borderTop: "1px solid var(--color-border, #e2e8f0)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            background: "var(--color-bg-subtle, #f8fafc)",
          }}
        >
          <div>
            {step > 1 && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setStep((s) => (s - 1) as any)}
                style={{ display: "flex", alignItems: "center", gap: 6 }}
              >
                <ChevronLeft size={14} /> Back
              </button>
            )}
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>

            {step < 4 ? (
              <button
                type="button"
                className="btn btn-primary"
                disabled={step === 1 && !selectedProvider}
                onClick={() => {
                  if (step === 2 && !connName.trim()) {
                    toast.error("Please provide a connection identifier.");
                    return;
                  }
                  setStep((s) => (s + 1) as any);
                }}
                style={{ display: "flex", alignItems: "center", gap: 6 }}
              >
                Next <ChevronRight size={14} />
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleFinishCreate}
                disabled={createConn.isPending}
                style={{ display: "flex", alignItems: "center", gap: 6 }}
              >
                {createConn.isPending && <Loader2 size={14} className="spin" />}
                {createConn.isPending ? "Creating..." : "Create Connection"}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
