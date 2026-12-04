import { useEffect, useState, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Cable,
  Edit2,
  Loader2,
  Plus,
  Power,
  PowerOff,
  Search,
  Trash2,
  Zap,
} from 'lucide-react';
import { useScopedNavigate } from '@/lib/appNavigation';
import { PageTabs } from '@/components/common/PageTabs';
import { AppTable, type AppTableColumn } from '@/components/common/AppTable';
import {
  useDeleteGitConnection,
  useGitConnections,
  useTestGitConnection,
  type GitConnection,
} from '@/modules/agents/hooks/useGitConnections';
import {
  useCatalogConnections,
  useDeleteCatalogConnection,
  useToggleConnectionStatus,
  useTestConnection,
  extractErrorMessage,
  type CatalogConnection,
} from '@/modules/agents/hooks/useCatalogConnections';
import { ProviderLogo } from '@/modules/agents/components/CreateConnectionWizard';
import { useToast } from '@/lib/toast';

type ConnectionsTab = 'all' | 'git';
type CategoryFilter = 'all' | 'database' | 'api' | 'observability';

const CONNECTION_TABS = [
  { value: 'all', label: 'External Connections' },
  { value: 'git', label: 'Git Servers' },
] as const satisfies readonly { value: ConnectionsTab; label: string }[];

const POPULAR_CONNECTORS = [
  { type_id: 'postgres', name: 'PostgreSQL', category: 'database' },
  { type_id: 'mysql', name: 'MySQL', category: 'database' },
  { type_id: 'mssql', name: 'SQL Server', category: 'database' },
  { type_id: 'snowflake', name: 'Snowflake', category: 'database' },
  { type_id: 'rest_api', name: 'REST API', category: 'api' },
  { type_id: 'loki', name: 'Grafana Loki', category: 'observability' },
  { type_id: 'prometheus', name: 'Prometheus', category: 'observability' },
  { type_id: 'bigquery', name: 'BigQuery', category: 'database' },
  { type_id: 'databricks', name: 'Databricks', category: 'database' },
  { type_id: 'oracle', name: 'Oracle', category: 'database' },
  { type_id: 'sqlite', name: 'SQLite', category: 'database' },
  { type_id: 'custom', name: 'Custom Webhook', category: 'custom' },
];

export default function ConnectionsPage() {
  const navigate = useScopedNavigate();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get('tab');
  const initialTab: ConnectionsTab =
    tabParam === 'git' || tabParam === 'all'
      ? tabParam
      : 'all';
  const [tab, setTab] = useState<ConnectionsTab>(initialTab);

  useEffect(() => {
    const t = searchParams.get('tab');
    if (t === 'git' || t === 'all') {
      setTab(t);
    } else if (!t) {
      setTab('all');
    }
  }, [searchParams]);

  const handleTabChange = (newTab: ConnectionsTab) => {
    setTab(newTab);
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (newTab === 'all') {
          next.delete('tab');
        } else {
          next.set('tab', newTab);
        }
        return next;
      },
      { replace: true },
    );
  };

  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<CategoryFilter>('all');

  // Testing feedback states
  const [testingRowId, setTestingRowId] = useState<string | null>(null);

  // Queries
  const { data: catalogConnections = [], isLoading: isLoadingCatalog } = useCatalogConnections();
  const { data: gitConnections = [], isLoading: isLoadingGit } = useGitConnections();

  const testGit = useTestGitConnection();
  const deleteGit = useDeleteGitConnection();

  const deleteCatalogConn = useDeleteCatalogConnection();
  const toggleStatus = useToggleConnectionStatus();
  const testConn = useTestConnection();

  async function handleTestCatalogConnection(row: CatalogConnection) {
    setTestingRowId(row.id);
    try {
      const res = await testConn.mutateAsync({ connection_id: row.id });
      if (res.success) {
        toast.success(`Connection "${row.name}" OK (${res.latency_ms}ms)`);
      } else {
        toast.error(`Test failed: ${res.message}`);
      }
    } catch (err: any) {
      toast.error(extractErrorMessage(err, 'Connection test failed'));
    } finally {
      setTestingRowId(null);
    }
  }

  async function handleToggleStatus(row: CatalogConnection) {
    try {
      const res = await toggleStatus.mutateAsync(row.id);
      toast.success(`Connection is now ${res.status}`);
    } catch (err: any) {
      toast.error(extractErrorMessage(err, 'Failed to update connection status'));
    }
  }

  async function confirmDelete(name: string, action: () => Promise<unknown>) {
    if (!confirm(`Delete connection "${name}"?`)) return;
    try {
      await action();
      toast.success('Connection deleted');
    } catch (err: any) {
      toast.error(extractErrorMessage(err, 'Failed to delete connection'));
    }
  }

  // ── Unified Catalog Connections Columns ──────────────────────────────────────
  const catalogColumns: AppTableColumn<CatalogConnection>[] = [
    {
      key: 'name',
      header: 'Connection / Asset',
      render: (row) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <ProviderLogo typeId={row.connector_type} size={24} />
          <div>
            <div style={{ fontWeight: 500, fontSize: '0.88rem', color: 'var(--color-text)' }}>{row.name}</div>
            <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted)', fontFamily: 'monospace', marginTop: 1 }}>
              {row.catalog && row.schema_name
                ? (row.full_name || `${row.catalog}.${row.schema_name}.${row.name}`)
                : 'Account Level'}
            </div>
          </div>
        </div>
      ),
    },
    {
      key: 'category',
      header: 'Category',
      render: (row) => (
        <span
          style={{
            textTransform: 'uppercase',
            fontSize: '0.70rem',
            fontWeight: 500,
            letterSpacing: '0.03em',
            padding: '2px 7px',
            borderRadius: 4,
            background: 'var(--color-surface-hover, #f1f5f9)',
            color: 'var(--color-text-muted)',
            border: '1px solid var(--color-border-subtle, transparent)',
          }}
        >
          {row.category}
        </span>
      ),
    },
    {
      key: 'connector_type',
      header: 'Type',
      render: (row) => (
        <span style={{ fontSize: '0.82rem', fontFamily: 'monospace', color: 'var(--color-text-muted)' }}>
          {row.connector_type}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (row) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span
            style={{
              width: 6,
              height: 6,
              borderRadius: '50%',
              background: row.status === 'active' ? 'var(--color-success, #10b981)' : 'var(--color-text-muted, #94a3b8)',
              opacity: row.status === 'active' ? 1 : 0.6,
            }}
          />
          <span
            style={{
              fontSize: '0.82rem',
              fontWeight: 450,
              color: row.status === 'active' ? 'var(--color-text)' : 'var(--color-text-muted)',
            }}
          >
            {row.status === 'active' ? 'Active' : 'Disabled'}
          </span>
        </div>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      align: 'right',
      className: 'app-table-actions',
      render: (row) => (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 4 }}>
          <button
            className="ghost-icon-btn"
            title="Test Connection"
            onClick={() => handleTestCatalogConnection(row)}
            disabled={testingRowId === row.id}
          >
            {testingRowId === row.id ? <Loader2 size={13} className="spin" /> : <Zap size={13} />}
          </button>
          <button
            className="ghost-icon-btn"
            title={row.status === 'active' ? 'Disable' : 'Enable'}
            onClick={() => handleToggleStatus(row)}
          >
            {row.status === 'active' ? <Power size={13} /> : <PowerOff size={13} />}
          </button>
          <button
            className="ghost-icon-btn"
            title="Delete"
            onClick={() => confirmDelete(row.name, () => deleteCatalogConn.mutateAsync(row.id))}
          >
            <Trash2 size={13} />
          </button>
        </div>
      ),
    },
  ];

  // ── Git Servers Columns ────────────────────────────────────────────────────
  const gitColumns: AppTableColumn<GitConnection>[] = [
    { key: 'name', header: 'Name', render: (row) => <div style={{ fontWeight: 500, fontSize: '0.88rem' }}>{row.name}</div> },
    { key: 'provider', header: 'Provider', render: (row) => <span style={{ fontSize: '0.82rem' }}>{row.provider === 'azure_devops' ? 'Azure DevOps' : 'GitHub'}</span> },
    { key: 'organization', header: 'Organization', className: 'app-table-muted', render: (row) => <span style={{ fontSize: '0.82rem' }}>{row.organization || '—'}</span> },
    { key: 'project', header: 'Project', render: (row) => <span style={{ fontSize: '0.82rem' }}>{row.default_project || '—'}</span> },
    { key: 'pat', header: 'PAT', render: (row) => <span style={{ fontSize: '0.80rem', color: 'var(--color-text-muted)' }}>{row.pat_configured ? 'Configured' : '—'}</span> },
    {
      key: 'actions',
      header: 'Actions',
      align: 'right',
      className: 'app-table-actions',
      render: (row) => (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 4 }}>
          <button className="ghost-icon-btn" title="Test" onClick={() => testGit.mutateAsync({ connId: row.id })}>
            <Cable size={13} />
          </button>
          <button className="ghost-icon-btn" title="Edit" onClick={() => navigate(`/connections/git-servers?edit=${row.id}`)}>
            <Edit2 size={13} />
          </button>
          <button className="ghost-icon-btn" title="Delete" onClick={() => confirmDelete(row.name, () => deleteGit.mutateAsync({ connId: row.id }))}>
            <Trash2 size={13} />
          </button>
        </div>
      ),
    },
  ];

  const filteredCatalogConnections = useMemo(() => {
    const q = search.trim().toLowerCase();
    return catalogConnections.filter((row) => {
      const matchCat = categoryFilter === 'all' || row.category === categoryFilter;
      const matchSearch =
        !q ||
        row.name.toLowerCase().includes(q) ||
        row.full_name?.toLowerCase().includes(q) ||
        row.connector_type.toLowerCase().includes(q) ||
        row.description?.toLowerCase().includes(q);
      return matchCat && matchSearch;
    });
  }, [catalogConnections, search, categoryFilter]);

  const filteredGitConnections = gitConnections.filter((row) =>
    !search.trim() || row.name.toLowerCase().includes(search.toLowerCase()) || row.provider.toLowerCase().includes(search.toLowerCase())
  );

  const categoryFilters = [
    { value: 'all', label: 'All' },
    { value: 'database', label: 'Databases' },
    { value: 'api', label: 'REST APIs' },
    { value: 'observability', label: 'Observability' },
  ] as const satisfies readonly { value: CategoryFilter; label: string }[];

  return (
    <div className="page-section connections-page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Connections</h1>
          <p className="page-subtitle">
            Manage external connections for databases, REST APIs, Loki, and Git. Models are configured in the AI Gateway.
          </p>
        </div>
        {tab === 'all' ? (
          <button className="btn btn-primary" onClick={() => navigate('/connections/create')}>
            <Plus size={15} /> Create Connection
          </button>
        ) : (
          <button className="btn btn-primary" onClick={() => navigate('/connections/git-servers')}>
            <Plus size={15} /> Add Git Server
          </button>
        )}
      </div>

      <PageTabs tabs={CONNECTION_TABS} value={tab} onChange={handleTabChange} />

      <div className="connections-toolbar">
        <div className="search-bar-wrapper">
          <Search size={14} className="search-icon" />
          <input
            className="search-input"
            placeholder={tab === 'all' ? 'Search connections...' : 'Search git servers...'}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        {tab === 'all' && (
          <div className="connections-toolbar-filters">
            {categoryFilters.map((cat) => (
              <button
                key={cat.value}
                type="button"
                className={categoryFilter === cat.value ? 'btn btn-outline is-active' : 'btn btn-outline'}
                onClick={() => setCategoryFilter(cat.value)}
              >
                {cat.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {tab === 'all' && (
        <>
          <div className="connections-connectors">
            {POPULAR_CONNECTORS.map((pc) => (
              <button
                key={pc.type_id}
                type="button"
                className="btn btn-outline"
                onClick={() => navigate(`/connections/create?provider=${pc.type_id}`)}
              >
                <ProviderLogo typeId={pc.type_id} size={16} />
                {pc.name}
              </button>
            ))}
          </div>
          <AppTable
            columns={catalogColumns}
            rows={filteredCatalogConnections}
            rowKey={(row) => row.id}
            emptyText="No external connections found. Create a connection or choose a connector above."
            isLoading={isLoadingCatalog}
          />
        </>
      )}

      {tab === 'git' && (
        <AppTable
          columns={gitColumns}
          rows={filteredGitConnections}
          rowKey={(row) => row.id}
          emptyText="No Git connections found."
          isLoading={isLoadingGit}
        />
      )}
    </div>
  );
}
