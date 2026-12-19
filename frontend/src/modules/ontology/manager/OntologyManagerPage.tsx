import { useCallback, useContext, useMemo, useRef, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BookMarked, Network, Plus, RefreshCw } from 'lucide-react';
import { DEFAULT_APP_ID, useScopedNavigate, useScopedPath } from '@/lib/appNavigation';
import { WorkspaceContext, useWorkspaceContext } from '@/lib/workspaceContext';
import { fetchMyWorkspaces } from '@/lib/userManagerApi';
import { extractApiError } from '@/lib/toast';
import * as ontologyApi from './api';
import type {
  CertificationStatus,
  OntologyDomain,
  OntologyMetricView,
  OntologyPage,
  OntologySuggestion,
} from './api';

function parseJsonField<T>(raw: string, fallback: T): T {
  const trimmed = raw.trim();
  if (!trimmed) return fallback;
  try {
    return JSON.parse(trimmed) as T;
  } catch {
    throw new Error('Invalid JSON in a structured field.');
  }
}

function domainLabel(domain: OntologyDomain): string {
  return domain.display_name || domain.name;
}

function StatusBadge({ status }: { status: string }) {
  const draft = status === 'draft';
  return (
    <span
      style={{
        fontSize: '0.7rem',
        fontWeight: 600,
        textTransform: 'uppercase',
        letterSpacing: '0.04em',
        padding: '2px 8px',
        borderRadius: 999,
        background: draft ? 'rgba(245,158,11,0.12)' : 'rgba(40,167,69,0.12)',
        color: draft ? '#B45309' : '#15803D',
      }}
    >
      {status}
    </span>
  );
}

function HealthRow({ health, workspaceLevel }: { health: ontologyApi.OntologyHealth | undefined; workspaceLevel: boolean }) {
  if (!health) return <div style={{ color: 'var(--color-text-muted)' }}>Loading health…</div>;
  return (
    <div style={{ display: 'flex', gap: 24, flexWrap: 'wrap' }}>
      {workspaceLevel && (
        <div>
          <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>finished turns</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 600 }}>{health.finished_turns}</div>
        </div>
      )}
      <div>
        <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>retrieved turns</div>
        <div style={{ fontSize: '1.35rem', fontWeight: 600 }}>{health.retrieved}</div>
      </div>
      <div>
        <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>cited turns</div>
        <div style={{ fontSize: '1.35rem', fontWeight: 600 }}>{health.cited}</div>
      </div>
    </div>
  );
}

function InlineError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div
      style={{
        marginTop: 8,
        padding: '8px 12px',
        borderRadius: 8,
        border: '1px solid rgba(239,68,68,0.35)',
        background: 'rgba(239,68,68,0.08)',
        color: 'var(--color-danger)',
        fontSize: '0.85rem',
      }}
    >
      {message}
    </div>
  );
}

export default function OntologyManagerPage() {
  const workspace = useContext(WorkspaceContext);
  if (!workspace) return <UnscopedManagerRedirect />;
  return <OntologyManagerBody />;
}

function UnscopedManagerRedirect() {
  const workspaces = useQuery({
    queryKey: ['um-my-workspaces'],
    queryFn: fetchMyWorkspaces,
    retry: false,
  });
  if (workspaces.isLoading) {
    return <div style={{ padding: 24 }}>Opening Ontology Manager…</div>;
  }
  if (workspaces.isError) {
    return (
      <div style={{ padding: 24 }}>
        <InlineError message={extractApiError(workspaces.error)} />
      </div>
    );
  }
  const rows = workspaces.data ?? [];
  let lastId: string | null = null;
  try {
    lastId = localStorage.getItem('compassx_last_workspace');
  } catch {
    lastId = null;
  }
  const matched = rows.find(
    (workspace) => workspace.workspace_id === lastId || workspace.workspace_slug === lastId,
  );
  const chosen = matched ?? rows.find((workspace) => workspace.is_default) ?? rows[0];
  const slug = chosen ? chosen.workspace_slug || chosen.workspace_id : null;
  if (slug) {
    return <Navigate to={`/w/${slug}/${DEFAULT_APP_ID}/ontology/manager`} replace />;
  }
  return <Navigate to="/workspace-picker" replace />;
}

function OntologyManagerBody() {
  const qc = useQueryClient();
  const workspace = useWorkspaceContext();
  const isWorkspaceAdmin = workspace.current_user_role === 'workspace_admin';
  const scopedPath = useScopedPath();
  const navigate = useScopedNavigate();

  const [selectedDomainId, setSelectedDomainId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [showCreateDomain, setShowCreateDomain] = useState(false);
  const [newDomainName, setNewDomainName] = useState('');
  const [createParentId, setCreateParentId] = useState<string | null>(null);
  const [createParentLabel, setCreateParentLabel] = useState('Workspace root');
  const [pageBusy, setPageBusy] = useState(false);
  const pageBusyRef = useRef(false);
  const [createdDraft, setCreatedDraft] = useState<OntologyPage | null>(null);
  const [pageCertBaseline, setPageCertBaseline] = useState<CertificationStatus>('none');

  const [pageEditorOpen, setPageEditorOpen] = useState(false);
  const [pageEditorReadOnly, setPageEditorReadOnly] = useState(false);
  const [editingPage, setEditingPage] = useState<OntologyPage | null>(null);
  const [pageDomainId, setPageDomainId] = useState('');
  const [pageTitle, setPageTitle] = useState('');
  const [pageDescription, setPageDescription] = useState('');
  const [pageBody, setPageBody] = useState('');
  const [pageSynonymsRaw, setPageSynonymsRaw] = useState('');
  const [pageRelatedKind, setPageRelatedKind] = useState('');
  const [pageRelatedId, setPageRelatedId] = useState('');
  const [pageSourceKind, setPageSourceKind] = useState('');
  const [pageSourceId, setPageSourceId] = useState('');
  const [pageSourceUrl, setPageSourceUrl] = useState('');
  const [pageCert, setPageCert] = useState<CertificationStatus>('none');

  const [metricFormOpen, setMetricFormOpen] = useState(false);
  const [metricEditing, setMetricEditing] = useState<OntologyMetricView | null>(null);
  const [mvCatalog, setMvCatalog] = useState('main');
  const [mvSchema, setMvSchema] = useState('ontology');
  const [mvName, setMvName] = useState('');
  const [mvDescription, setMvDescription] = useState('');
  const [mvSourceCatalog, setMvSourceCatalog] = useState('main');
  const [mvSourceSchema, setMvSourceSchema] = useState('');
  const [mvSourceTable, setMvSourceTable] = useState('');
  const [mvJoinsJson, setMvJoinsJson] = useState('[]');
  const [mvFilters, setMvFilters] = useState('');
  const [mvDimensionsJson, setMvDimensionsJson] = useState('[]');
  const [mvMeasuresJson, setMvMeasuresJson] = useState('[]');
  const [mvGrainRaw, setMvGrainRaw] = useState('');
  const [mvInterval, setMvInterval] = useState('60');

  const [addToDomainTarget, setAddToDomainTarget] = useState<Record<string, string>>({});

  const invalidateOntology = useCallback(() => {
    qc.invalidateQueries({ queryKey: ['ontology-domains'] });
    qc.invalidateQueries({ queryKey: ['ontology-pages'] });
    qc.invalidateQueries({ queryKey: ['ontology-health'] });
    qc.invalidateQueries({ queryKey: ['ontology-suggestions'] });
    qc.invalidateQueries({ queryKey: ['ontology-metric-views'] });
  }, [qc]);

  const domainsQuery = useQuery({
    queryKey: ['ontology-domains'],
    queryFn: ontologyApi.fetchDomains,
  });
  const domains = domainsQuery.data ?? [];

  const pagesQuery = useQuery({
    queryKey: ['ontology-pages'],
    queryFn: ontologyApi.fetchPages,
  });
  const pages = pagesQuery.data ?? [];

  const workspaceHealthQuery = useQuery({
    queryKey: ['ontology-health', null],
    queryFn: () => ontologyApi.fetchHealth(null),
    enabled: selectedDomainId === null,
  });
  const workspaceHealth = workspaceHealthQuery.data;

  const domainHealthQuery = useQuery({
    queryKey: ['ontology-health', selectedDomainId],
    queryFn: () => ontologyApi.fetchHealth(selectedDomainId!),
    enabled: selectedDomainId !== null,
  });
  const domainHealth = domainHealthQuery.data;

  const suggestionsQuery = useQuery({
    queryKey: ['ontology-suggestions'],
    queryFn: ontologyApi.fetchSuggestions,
  });
  const suggestions = suggestionsQuery.data ?? [];

  const metricViewsQuery = useQuery({
    queryKey: ['ontology-metric-views'],
    queryFn: ontologyApi.fetchMetricViews,
  });
  const metricViews = metricViewsQuery.data ?? [];

  const selectedDomain = useMemo(
    () => domains.find((d) => d.id === selectedDomainId) ?? null,
    [domains, selectedDomainId],
  );

  const subdomains = useMemo(
    () => (selectedDomainId ? domains.filter((d) => d.parent_id === selectedDomainId) : []),
    [domains, selectedDomainId],
  );

  const domainPages = useMemo(
    () => (selectedDomainId ? pages.filter((p) => p.domain_id === selectedDomainId) : []),
    [pages, selectedDomainId],
  );

  const onlyGeneralVisible = domains.length === 1 && domains[0]?.is_general;
  const showEmptyCopy = onlyGeneralVisible && !isWorkspaceAdmin;

  const manageableDomains = useMemo(
    () => domains.filter((d) => !d.is_general),
    [domains],
  );

  const runMutation = <T,>(
    fn: () => Promise<T>,
    onSuccess?: (result: T) => void,
  ) => {
    setActionError(null);
    fn()
      .then((result) => {
        invalidateOntology();
        onSuccess?.(result);
      })
      .catch((err) => setActionError(extractApiError(err)));
  };

  const createDomainMut = useMutation({
    mutationFn: (body: { name: string; parent_id?: string | null }) => ontologyApi.createDomain(body),
    onSuccess: (domain) => {
      invalidateOntology();
      setShowCreateDomain(false);
      setNewDomainName('');
      setSelectedDomainId(domain.id);
      setActionError(null);
    },
    onError: (err) => setActionError(extractApiError(err)),
  });

  const publishDomainMut = useMutation({
    mutationFn: ontologyApi.publishDomain,
    onSuccess: () => {
      invalidateOntology();
      setActionError(null);
    },
    onError: (err) => setActionError(extractApiError(err)),
  });

  const openCreateDomain = (parent: OntologyDomain | null) => {
    setShowCreateDomain(true);
    setNewDomainName('');
    setActionError(null);
    if (parent && !parent.is_general) {
      setCreateParentId(parent.id);
      setCreateParentLabel(domainLabel(parent));
      return;
    }
    setCreateParentId(null);
    setCreateParentLabel('Workspace root');
  };

  const openNewPageEditor = (domainId?: string) => {
    setPageEditorReadOnly(false);
    setEditingPage(null);
    setCreatedDraft(null);
    setPageDomainId(domainId ?? selectedDomainId ?? domains.find((d) => !d.is_general)?.id ?? '');
    setPageTitle('');
    setPageDescription('');
    setPageBody('');
    setPageSynonymsRaw('');
    setPageRelatedKind('');
    setPageRelatedId('');
    setPageSourceKind('');
    setPageSourceId('');
    setPageSourceUrl('');
    setPageCert('none');
    setPageCertBaseline('none');
    setPageEditorOpen(true);
    setActionError(null);
  };

  const openExistingPage = (page: OntologyPage) => {
    setPageEditorReadOnly(true);
    setEditingPage(page);
    setPageDomainId(page.domain_id);
    setPageTitle(page.title);
    setPageDescription(page.description ?? '');
    setPageBody(page.body ?? '');
    setPageSynonymsRaw((page.synonyms ?? []).join('\n'));
    setPageRelatedKind('');
    setPageRelatedId('');
    setPageSourceKind('');
    setPageSourceId('');
    setPageSourceUrl('');
    const cert: CertificationStatus =
      page.certification === 'certified' || page.certification === 'deprecated' ? page.certification : 'none';
    setPageCert(cert);
    setPageCertBaseline(cert);
    setCreatedDraft(null);
    setPageEditorOpen(true);
    setActionError(null);
  };

  const loadMetricIntoForm = (view: OntologyMetricView | null) => {
    setMetricEditing(view);
    if (!view) {
      setMvCatalog('main');
      setMvSchema('ontology');
      setMvName('');
      setMvDescription('');
      setMvSourceCatalog('main');
      setMvSourceSchema('');
      setMvSourceTable('');
      setMvJoinsJson('[]');
      setMvFilters('');
      setMvDimensionsJson('[]');
      setMvMeasuresJson('[]');
      setMvGrainRaw('');
      setMvInterval('60');
      return;
    }
    setMvCatalog(view.catalog_name);
    setMvSchema(view.schema_name);
    setMvName(view.name);
    setMvDescription(view.description ?? '');
    setMvSourceCatalog(view.source_catalog);
    setMvSourceSchema(view.source_schema);
    setMvSourceTable(view.source_table);
    setMvJoinsJson(JSON.stringify(view.joins ?? [], null, 2));
    setMvFilters(view.filters ?? '');
    setMvDimensionsJson(JSON.stringify(view.dimensions ?? [], null, 2));
    setMvMeasuresJson(JSON.stringify(view.measures ?? [], null, 2));
    setMvGrainRaw((view.materialization_dimensions ?? []).join(', '));
    setMvInterval(String(view.refresh_interval_minutes ?? 60));
  };

  const saveNewPage = () => {
    if (pageBusyRef.current) return;
    const synonyms = pageSynonymsRaw
      .split(/\n|,/)
      .map((s) => s.trim())
      .filter(Boolean);
    pageBusyRef.current = true;
    setPageBusy(true);
    setActionError(null);
    (async () => {
      let page = createdDraft;
      if (!page) {
        const created = await ontologyApi.createPage({
          domain_id: pageDomainId,
          title: pageTitle,
          description: pageDescription || null,
          body: pageBody || null,
          synonyms: synonyms.length ? synonyms : null,
        });
        if (pages.some((existing) => existing.id === created.id)) {
          throw new Error('A page with this title is already published in this domain.');
        }
        page = created;
        setCreatedDraft(created);
      }
      if (pageRelatedKind && pageRelatedId) {
        await ontologyApi.addPageAsset(page.id, {
          role: 'related',
          asset_kind: pageRelatedKind,
          asset_id: pageRelatedId,
        });
      }
      if (pageSourceKind && (pageSourceId || pageSourceUrl)) {
        await ontologyApi.addPageAsset(page.id, {
          role: 'source',
          asset_kind: pageSourceKind,
          asset_id: pageSourceId || null,
          external_url: pageSourceUrl || null,
        });
      }
      setEditingPage(page);
      setPageEditorReadOnly(true);
      setCreatedDraft(null);
      invalidateOntology();
    })()
      .catch((err) => setActionError(extractApiError(err)))
      .finally(() => {
        pageBusyRef.current = false;
        setPageBusy(false);
      });
  };

  const savePageAssetsAndCert = () => {
    if (pageBusyRef.current || !editingPage || !pageEditorReadOnly) return;
    const pageId = editingPage.id;
    const domainId = editingPage.domain_id;
    pageBusyRef.current = true;
    setPageBusy(true);
    setActionError(null);
    (async () => {
      if (pageRelatedKind && pageRelatedId) {
        await ontologyApi.addPageAsset(pageId, {
          role: 'related',
          asset_kind: pageRelatedKind,
          asset_id: pageRelatedId,
        });
      }
      if (pageSourceKind && (pageSourceId || pageSourceUrl)) {
        await ontologyApi.addPageAsset(pageId, {
          role: 'source',
          asset_kind: pageSourceKind,
          asset_id: pageSourceId || null,
          external_url: pageSourceUrl || null,
        });
      }
      if (pageCert !== pageCertBaseline) {
        await ontologyApi.setCertification({
          kind: 'page',
          asset_id: pageId,
          status: pageCert,
          domain_ids: [domainId],
        });
        setPageCertBaseline(pageCert);
      }
      invalidateOntology();
    })()
      .catch((err) => setActionError(extractApiError(err)))
      .finally(() => {
        pageBusyRef.current = false;
        setPageBusy(false);
      });
  };

  const submitMetricView = () => {
    try {
      const joins = parseJsonField(mvJoinsJson, [] as ontologyApi.MetricViewJoin[]);
      const dimensions = parseJsonField(mvDimensionsJson, [] as ontologyApi.MetricViewField[]);
      const measures = parseJsonField(mvMeasuresJson, [] as ontologyApi.MetricViewField[]);
      const materialization_dimensions = mvGrainRaw
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const refresh_interval_minutes = Math.max(5, parseInt(mvInterval, 10) || 5);
      const body: ontologyApi.CreateMetricViewBody = {
        catalog_name: mvCatalog,
        schema_name: mvSchema,
        name: mvName,
        description: mvDescription || undefined,
        source_catalog: mvSourceCatalog,
        source_schema: mvSourceSchema,
        source_table: mvSourceTable,
        joins,
        filters: mvFilters || undefined,
        dimensions,
        measures,
        materialization_dimensions,
        refresh_interval_minutes,
      };
      const domainId = metricEditing ? metricEditing.domain_id : selectedDomainId;
      if (domainId) body.domain_id = domainId;
      runMutation(
        () => ontologyApi.createMetricView(body),
        () => {
          setMetricFormOpen(false);
          loadMetricIntoForm(null);
        },
      );
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    }
  };

  const renderSuggestion = (item: OntologySuggestion, index: number) => {
    if (item.action === 'add_to_domain') {
      const key = `${item.asset_kind}-${item.asset_id}-${index}`;
      const targetId = addToDomainTarget[key] ?? manageableDomains[0]?.id ?? '';
      return (
        <div
          key={key}
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: 8,
            alignItems: 'center',
            padding: '10px 12px',
            border: '1px solid var(--color-border)',
            borderRadius: 8,
          }}
        >
          <span style={{ flex: '1 1 200px' }}>
            Add {item.asset_kind} <code>{item.asset_id}</code> to a domain
          </span>
          <select
            className="form-input"
            style={{ minWidth: 160 }}
            value={targetId}
            onChange={(e) => setAddToDomainTarget((prev) => ({ ...prev, [key]: e.target.value }))}
          >
            {manageableDomains.map((d) => (
              <option key={d.id} value={d.id}>
                {domainLabel(d)}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={!targetId || !item.asset_kind || !item.asset_id}
            onClick={() =>
              runMutation(() =>
                ontologyApi.addDomainAsset(targetId, {
                  asset_kind: item.asset_kind!,
                  asset_id: item.asset_id!,
                }),
              )
            }
          >
            Add to domain
          </button>
        </div>
      );
    }
    if (item.action === 'write_page') {
      return (
        <div
          key={`write-${item.snippet_id}-${index}`}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 12,
            padding: '10px 12px',
            border: '1px solid var(--color-border)',
            borderRadius: 8,
          }}
        >
          <span>
            Write a Page for snippet <code>{item.snippet_id}</code>
          </span>
          <button type="button" className="btn btn-secondary" onClick={() => openNewPageEditor()}>
            Open Page editor
          </button>
        </div>
      );
    }
    if (item.action === 'review_domain') {
      return (
        <div
          key={`review-${item.domain_id}-${index}`}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 12,
            padding: '10px 12px',
            border: '1px solid var(--color-border)',
            borderRadius: 8,
          }}
        >
          <span>
            Review domain coverage for <code>{item.domain_id}</code>
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => item.domain_id && setSelectedDomainId(item.domain_id)}
          >
            Select domain
          </button>
        </div>
      );
    }
    return null;
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '1rem 1.5rem 0.75rem',
          flexWrap: 'wrap',
          gap: 12,
        }}
      >
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <BookMarked size={20} style={{ color: 'var(--color-primary)' }} />
            <h1 className="page-title" style={{ margin: 0 }}>
              Ontology Manager
            </h1>
          </div>
          <p className="page-subtitle" style={{ marginTop: 2 }}>
            Domains, Pages, metric views, and the review queue for this workspace.
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => navigate(scopedPath('/ontology'))}>
          <Network size={15} /> Ontology graph
        </button>
      </div>

      <div style={{ display: 'flex', flex: 1, minHeight: 0, gap: 0 }}>
        <aside
          style={{
            width: 280,
            flexShrink: 0,
            borderRight: '1px solid var(--color-border)',
            padding: '0.75rem 0.75rem 1rem',
            overflow: 'auto',
          }}
        >
          <button
            type="button"
            className={`btn ${selectedDomainId === null ? 'btn-primary' : 'btn-secondary'}`}
            style={{ width: '100%', marginBottom: 10, justifyContent: 'flex-start' }}
            onClick={() => setSelectedDomainId(null)}
          >
            Workspace overview
          </button>

          {domainsQuery.isLoading ? (
            <div style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem' }}>Loading domains…</div>
          ) : domainsQuery.isError ? (
            <InlineError message={extractApiError(domainsQuery.error)} />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {domains.map((domain) => (
                <button
                  key={domain.id}
                  type="button"
                  className={`btn ${selectedDomainId === domain.id ? 'btn-primary' : 'btn-ghost'}`}
                  style={{ justifyContent: 'flex-start', textAlign: 'left' }}
                  onClick={() => setSelectedDomainId(domain.id)}
                >
                  <span style={{ flex: 1 }}>{domainLabel(domain)}</span>
                  {domain.status === 'draft' && <StatusBadge status="draft" />}
                </button>
              ))}
            </div>
          )}

          <div style={{ marginTop: 16 }}>
            {showEmptyCopy ? (
              <p style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)', margin: 0 }}>
                This workspace has no domains yet.
              </p>
            ) : isWorkspaceAdmin || manageableDomains.length > 0 ? (
              <button
                type="button"
                className="btn btn-secondary"
                style={{ width: '100%' }}
                onClick={() => openCreateDomain(selectedDomain)}
              >
                <Plus size={14} /> Create domain
              </button>
            ) : null}
          </div>
        </aside>

        <main style={{ flex: 1, overflow: 'auto', padding: '1rem 1.5rem 1.5rem' }}>
          <InlineError message={actionError} />

          {showCreateDomain && (
            <section
              style={{
                marginBottom: 20,
                padding: 16,
                border: '1px solid var(--color-border)',
                borderRadius: 12,
              }}
            >
              <h2 style={{ margin: '0 0 12px', fontSize: '1rem' }}>Create domain</h2>
              <div style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)', marginBottom: 10 }}>
                Parent: {createParentLabel}
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'flex-end' }}>
                <label style={{ flex: '1 1 200px' }}>
                  <div style={{ fontSize: '0.75rem', marginBottom: 4 }}>Name</div>
                  <input
                    className="form-input"
                    value={newDomainName}
                    onChange={(e) => setNewDomainName(e.target.value)}
                    placeholder="sales_metrics"
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!newDomainName.trim()}
                  onClick={() =>
                    createDomainMut.mutate({
                      name: newDomainName.trim(),
                      parent_id: createParentId,
                    })
                  }
                >
                  Create
                </button>
                <button type="button" className="btn btn-ghost" onClick={() => setShowCreateDomain(false)}>
                  Cancel
                </button>
              </div>
            </section>
          )}

          {selectedDomainId === null ? (
            <>
              <section style={{ marginBottom: 28 }}>
                <h2 style={{ fontSize: '1rem', marginBottom: 12 }}>Workspace health</h2>
                {workspaceHealthQuery.isError ? (
                  <InlineError message={extractApiError(workspaceHealthQuery.error)} />
                ) : (
                  <HealthRow health={workspaceHealth} workspaceLevel />
                )}
              </section>

              <section style={{ marginBottom: 28 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <h2 style={{ fontSize: '1rem', margin: 0 }}>Review queue</h2>
                </div>
                {suggestionsQuery.isError ? (
                  <InlineError message={extractApiError(suggestionsQuery.error)} />
                ) : suggestions.length === 0 ? (
                  <div style={{ color: 'var(--color-text-muted)', fontSize: '0.9rem' }}>No suggestions right now.</div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {suggestions.map(renderSuggestion)}
                  </div>
                )}
              </section>

              <section style={{ marginBottom: 28 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <h2 style={{ fontSize: '1rem', margin: 0 }}>Metric views</h2>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      setMetricFormOpen(true);
                      loadMetricIntoForm(null);
                    }}
                  >
                    <Plus size={14} /> New metric view
                  </button>
                </div>
                {metricViewsQuery.isError ? (
                  <InlineError message={extractApiError(metricViewsQuery.error)} />
                ) : metricViews.length === 0 ? (
                  <div style={{ color: 'var(--color-text-muted)' }}>No metric views in this workspace yet.</div>
                ) : (
                  <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {metricViews.map((view) => (
                      <li
                        key={view.id}
                        style={{
                          padding: '12px 14px',
                          border: '1px solid var(--color-border)',
                          borderRadius: 8,
                          display: 'flex',
                          flexWrap: 'wrap',
                          gap: 10,
                          alignItems: 'center',
                        }}
                      >
                        <div style={{ flex: '1 1 220px' }}>
                          <div style={{ fontWeight: 600 }}>
                            {view.catalog_name}.{view.schema_name}.{view.name}
                          </div>
                          {view.description && (
                            <div style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)' }}>{view.description}</div>
                          )}
                          {view.last_error && (
                            <div style={{ fontSize: '0.8rem', color: 'var(--color-danger)', marginTop: 4 }}>
                              {view.last_error}
                            </div>
                          )}
                        </div>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => {
                            setMetricFormOpen(true);
                            loadMetricIntoForm(view);
                          }}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => runMutation(() => ontologyApi.refreshMetricView(view.id))}
                        >
                          <RefreshCw size={14} /> Refresh
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          ) : selectedDomain ? (
            <>
              <section style={{ marginBottom: 20 }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'flex-start' }}>
                  <div style={{ flex: 1 }}>
                    <h2 style={{ margin: '0 0 6px', fontSize: '1.25rem' }}>{domainLabel(selectedDomain)}</h2>
                    {selectedDomain.subtitle && (
                      <div style={{ color: 'var(--color-text-muted)', marginBottom: 8 }}>{selectedDomain.subtitle}</div>
                    )}
                    <StatusBadge status={selectedDomain.status} />
                    <p style={{ marginTop: 12, whiteSpace: 'pre-wrap' }}>
                      {selectedDomain.description || 'No description yet.'}
                    </p>
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {selectedDomain.status === 'draft' && !selectedDomain.is_general && (
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={() => publishDomainMut.mutate(selectedDomain.id)}
                      >
                        Publish domain
                      </button>
                    )}
                    {!selectedDomain.is_general && (
                      <button type="button" className="btn btn-secondary" onClick={() => openNewPageEditor(selectedDomain.id)}>
                        <Plus size={14} /> Create Page
                      </button>
                    )}
                    {!selectedDomain.is_general && (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => openCreateDomain(selectedDomain)}
                      >
                        <Plus size={14} /> Create subdomain
                      </button>
                    )}
                  </div>
                </div>
              </section>

              <section style={{ marginBottom: 24 }}>
                <h3 style={{ fontSize: '0.95rem' }}>Domain health</h3>
                {domainHealthQuery.isError ? (
                  <InlineError message={extractApiError(domainHealthQuery.error)} />
                ) : (
                  <HealthRow health={domainHealth} workspaceLevel={false} />
                )}
              </section>

              <section style={{ marginBottom: 24 }}>
                <h3 style={{ fontSize: '0.95rem', marginBottom: 8 }}>Subdomains</h3>
                {subdomains.length === 0 ? (
                  <div style={{ color: 'var(--color-text-muted)' }}>No direct subdomains.</div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {subdomains.map((d) => (
                      <li key={d.id}>
                        <button type="button" className="btn btn-ghost" onClick={() => setSelectedDomainId(d.id)}>
                          {domainLabel(d)}
                        </button>{' '}
                        <StatusBadge status={d.status} />
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section>
                <h3 style={{ fontSize: '0.95rem', marginBottom: 8 }}>Pages</h3>
                {pagesQuery.isError ? (
                  <InlineError message={extractApiError(pagesQuery.error)} />
                ) : domainPages.length === 0 ? (
                  <div style={{ color: 'var(--color-text-muted)' }}>No Pages in this domain yet.</div>
                ) : (
                  <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {domainPages.map((page) => (
                      <li key={page.id}>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          style={{ width: '100%', justifyContent: 'flex-start', textAlign: 'left' }}
                          onClick={() => openExistingPage(page)}
                        >
                          <span style={{ fontWeight: 600 }}>{page.title}</span>
                          <span style={{ marginLeft: 8 }}>
                            <StatusBadge status={page.status} />
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          ) : null}

          {metricFormOpen && (
            <section
              style={{
                marginTop: 24,
                padding: 16,
                border: '1px solid var(--color-border)',
                borderRadius: 12,
              }}
            >
              <h2 style={{ marginTop: 0, fontSize: '1rem' }}>
                {metricEditing ? 'Metric view' : 'New metric view'}
              </h2>
              <MetricViewForm
                mvCatalog={mvCatalog}
                setMvCatalog={setMvCatalog}
                mvSchema={mvSchema}
                setMvSchema={setMvSchema}
                mvName={mvName}
                setMvName={setMvName}
                mvDescription={mvDescription}
                setMvDescription={setMvDescription}
                mvSourceCatalog={mvSourceCatalog}
                setMvSourceCatalog={setMvSourceCatalog}
                mvSourceSchema={mvSourceSchema}
                setMvSourceSchema={setMvSourceSchema}
                mvSourceTable={mvSourceTable}
                setMvSourceTable={setMvSourceTable}
                mvJoinsJson={mvJoinsJson}
                setMvJoinsJson={setMvJoinsJson}
                mvFilters={mvFilters}
                setMvFilters={setMvFilters}
                mvDimensionsJson={mvDimensionsJson}
                setMvDimensionsJson={setMvDimensionsJson}
                mvMeasuresJson={mvMeasuresJson}
                setMvMeasuresJson={setMvMeasuresJson}
                mvGrainRaw={mvGrainRaw}
                setMvGrainRaw={setMvGrainRaw}
                mvInterval={mvInterval}
                setMvInterval={setMvInterval}
                onCancel={() => {
                  setMetricFormOpen(false);
                  loadMetricIntoForm(null);
                }}
                onSave={submitMetricView}
                onRefresh={
                  metricEditing
                    ? () => runMutation(() => ontologyApi.refreshMetricView(metricEditing.id))
                    : undefined
                }
                lastError={metricEditing?.last_error ?? null}
                identityLocked={Boolean(metricEditing)}
              />
            </section>
          )}

          {pageEditorOpen && (
            <section
              style={{
                marginTop: 24,
                padding: 16,
                border: '1px solid var(--color-border)',
                borderRadius: 12,
              }}
            >
              <h2 style={{ marginTop: 0, fontSize: '1rem' }}>Page editor</h2>
              <PageEditorForm
                readOnly={pageEditorReadOnly}
                pageDomainId={pageDomainId}
                setPageDomainId={setPageDomainId}
                domains={domains}
                pageTitle={pageTitle}
                setPageTitle={setPageTitle}
                pageDescription={pageDescription}
                setPageDescription={setPageDescription}
                pageBody={pageBody}
                setPageBody={setPageBody}
                pageSynonymsRaw={pageSynonymsRaw}
                setPageSynonymsRaw={setPageSynonymsRaw}
                pageRelatedKind={pageRelatedKind}
                setPageRelatedKind={setPageRelatedKind}
                pageRelatedId={pageRelatedId}
                setPageRelatedId={setPageRelatedId}
                pageSourceKind={pageSourceKind}
                setPageSourceKind={setPageSourceKind}
                pageSourceId={pageSourceId}
                setPageSourceId={setPageSourceId}
                pageSourceUrl={pageSourceUrl}
                setPageSourceUrl={setPageSourceUrl}
                pageCert={pageCert}
                setPageCert={setPageCert}
                editingPage={editingPage}
                onClose={() => setPageEditorOpen(false)}
                onCreate={saveNewPage}
                onSaveAssets={savePageAssetsAndCert}
                busy={pageBusy}
                onPublish={
                  editingPage
                    ? () => runMutation(() => ontologyApi.publishPage(editingPage.id))
                    : undefined
                }
              />
            </section>
          )}
        </main>
      </div>
    </div>
  );
}

function PageEditorForm(props: {
  readOnly: boolean;
  pageDomainId: string;
  setPageDomainId: (v: string) => void;
  domains: OntologyDomain[];
  pageTitle: string;
  setPageTitle: (v: string) => void;
  pageDescription: string;
  setPageDescription: (v: string) => void;
  pageBody: string;
  setPageBody: (v: string) => void;
  pageSynonymsRaw: string;
  setPageSynonymsRaw: (v: string) => void;
  pageRelatedKind: string;
  setPageRelatedKind: (v: string) => void;
  pageRelatedId: string;
  setPageRelatedId: (v: string) => void;
  pageSourceKind: string;
  setPageSourceKind: (v: string) => void;
  pageSourceId: string;
  setPageSourceId: (v: string) => void;
  pageSourceUrl: string;
  setPageSourceUrl: (v: string) => void;
  pageCert: CertificationStatus;
  setPageCert: (v: CertificationStatus) => void;
  editingPage: OntologyPage | null;
  onClose: () => void;
  onCreate: () => void;
  onSaveAssets: () => void;
  onPublish?: () => void;
  busy: boolean;
}) {
  const {
    readOnly,
    pageDomainId,
    setPageDomainId,
    domains,
    pageTitle,
    setPageTitle,
    pageDescription,
    setPageDescription,
    pageBody,
    setPageBody,
    pageSynonymsRaw,
    setPageSynonymsRaw,
    pageRelatedKind,
    setPageRelatedKind,
    pageRelatedId,
    setPageRelatedId,
    pageSourceKind,
    setPageSourceKind,
    pageSourceId,
    setPageSourceId,
    pageSourceUrl,
    setPageSourceUrl,
    pageCert,
    setPageCert,
    editingPage,
    onClose,
    onCreate,
    onSaveAssets,
    onPublish,
    busy,
  } = props;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {editingPage && (
        <div>
          <StatusBadge status={editingPage.status} />
        </div>
      )}
      <label>
        <div style={{ fontSize: '0.75rem', marginBottom: 4 }}>Domain</div>
        <select
          className="form-input"
          value={pageDomainId}
          disabled={readOnly}
          onChange={(e) => setPageDomainId(e.target.value)}
        >
          {domains.filter((d) => !d.is_general).map((d) => (
            <option key={d.id} value={d.id}>
              {domainLabel(d)}
            </option>
          ))}
        </select>
      </label>
      <label>
        <div style={{ fontSize: '0.75rem', marginBottom: 4 }}>Title</div>
        <input className="form-input" value={pageTitle} disabled={readOnly} onChange={(e) => setPageTitle(e.target.value)} />
      </label>
      <label>
        <div style={{ fontSize: '0.75rem', marginBottom: 4 }}>Description</div>
        <input
          className="form-input"
          value={pageDescription}
          disabled={readOnly}
          onChange={(e) => setPageDescription(e.target.value)}
        />
      </label>
      <label>
        <div style={{ fontSize: '0.75rem', marginBottom: 4 }}>Body (markdown)</div>
        <textarea
          className="form-input"
          rows={8}
          value={pageBody}
          disabled={readOnly}
          onChange={(e) => setPageBody(e.target.value)}
        />
      </label>
      <label>
        <div style={{ fontSize: '0.75rem', marginBottom: 4 }}>Synonyms (one per line)</div>
        <textarea
          className="form-input"
          rows={3}
          value={pageSynonymsRaw}
          disabled={readOnly}
          onChange={(e) => setPageSynonymsRaw(e.target.value)}
        />
      </label>
      <fieldset style={{ border: '1px solid var(--color-border)', borderRadius: 8, padding: 12 }}>
        <legend style={{ fontSize: '0.8rem' }}>Related asset</legend>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <input
            className="form-input"
            placeholder="asset_kind"
            value={pageRelatedKind}
            onChange={(e) => setPageRelatedKind(e.target.value)}
          />
          <input
            className="form-input"
            placeholder="asset_id"
            value={pageRelatedId}
            onChange={(e) => setPageRelatedId(e.target.value)}
          />
        </div>
      </fieldset>
      <fieldset style={{ border: '1px solid var(--color-border)', borderRadius: 8, padding: 12 }}>
        <legend style={{ fontSize: '0.8rem' }}>Source</legend>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <input
            className="form-input"
            placeholder="asset_kind"
            value={pageSourceKind}
            onChange={(e) => setPageSourceKind(e.target.value)}
          />
          <input
            className="form-input"
            placeholder="asset_id"
            value={pageSourceId}
            onChange={(e) => setPageSourceId(e.target.value)}
          />
          <input
            className="form-input"
            placeholder="external_url"
            value={pageSourceUrl}
            onChange={(e) => setPageSourceUrl(e.target.value)}
          />
        </div>
      </fieldset>
      {editingPage && (
        <label>
          <div style={{ fontSize: '0.75rem', marginBottom: 4 }}>Certification</div>
          <select
            className="form-input"
            value={pageCert}
            onChange={(e) => setPageCert(e.target.value as CertificationStatus)}
          >
            <option value="certified">Certified</option>
            <option value="deprecated">Deprecated</option>
            <option value="none">None</option>
          </select>
        </label>
      )}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {!readOnly ? (
          <button type="button" className="btn btn-primary" onClick={onCreate} disabled={busy}>
            Create Page
          </button>
        ) : (
          <>
            <button type="button" className="btn btn-secondary" onClick={onSaveAssets} disabled={busy}>
              Save assets & certification
            </button>
            {editingPage?.status === 'draft' && onPublish && (
              <button type="button" className="btn btn-primary" onClick={onPublish}>
                Publish Page
              </button>
            )}
          </>
        )}
        <button type="button" className="btn btn-ghost" onClick={onClose}>
          Close
        </button>
      </div>
    </div>
  );
}

function MetricViewForm(props: {
  mvCatalog: string;
  setMvCatalog: (v: string) => void;
  mvSchema: string;
  setMvSchema: (v: string) => void;
  mvName: string;
  setMvName: (v: string) => void;
  mvDescription: string;
  setMvDescription: (v: string) => void;
  mvSourceCatalog: string;
  setMvSourceCatalog: (v: string) => void;
  mvSourceSchema: string;
  setMvSourceSchema: (v: string) => void;
  mvSourceTable: string;
  setMvSourceTable: (v: string) => void;
  mvJoinsJson: string;
  setMvJoinsJson: (v: string) => void;
  mvFilters: string;
  setMvFilters: (v: string) => void;
  mvDimensionsJson: string;
  setMvDimensionsJson: (v: string) => void;
  mvMeasuresJson: string;
  setMvMeasuresJson: (v: string) => void;
  mvGrainRaw: string;
  setMvGrainRaw: (v: string) => void;
  mvInterval: string;
  setMvInterval: (v: string) => void;
  onCancel: () => void;
  onSave: () => void;
  onRefresh?: () => void;
  lastError: string | null;
  identityLocked: boolean;
}) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {props.lastError && (
        <div style={{ color: 'var(--color-danger)', fontSize: '0.85rem' }}>{props.lastError}</div>
      )}
      <div className="metric-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(160px,1fr))', gap: 10 }}>
        <label>
          <div>Catalog</div>
          <input className="form-input" value={props.mvCatalog} disabled={props.identityLocked} onChange={(e) => props.setMvCatalog(e.target.value)} />
        </label>
        <label>
          <div>Schema</div>
          <input className="form-input" value={props.mvSchema} disabled={props.identityLocked} onChange={(e) => props.setMvSchema(e.target.value)} />
        </label>
        <label>
          <div>Name</div>
          <input className="form-input" value={props.mvName} disabled={props.identityLocked} onChange={(e) => props.setMvName(e.target.value)} />
        </label>
      </div>
      <label>
        <div>Description</div>
        <input className="form-input" value={props.mvDescription} onChange={(e) => props.setMvDescription(e.target.value)} />
      </label>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(140px,1fr))', gap: 10 }}>
        <label>
          <div>Source catalog</div>
          <input
            className="form-input"
            value={props.mvSourceCatalog}
            onChange={(e) => props.setMvSourceCatalog(e.target.value)}
          />
        </label>
        <label>
          <div>Source schema</div>
          <input
            className="form-input"
            value={props.mvSourceSchema}
            onChange={(e) => props.setMvSourceSchema(e.target.value)}
          />
        </label>
        <label>
          <div>Source table</div>
          <input
            className="form-input"
            value={props.mvSourceTable}
            onChange={(e) => props.setMvSourceTable(e.target.value)}
          />
        </label>
      </div>
      <label>
        <div>Joins (JSON)</div>
        <textarea className="form-input" rows={4} value={props.mvJoinsJson} onChange={(e) => props.setMvJoinsJson(e.target.value)} />
      </label>
      <label>
        <div>Filters</div>
        <input className="form-input" value={props.mvFilters} onChange={(e) => props.setMvFilters(e.target.value)} />
      </label>
      <label>
        <div>Dimensions (JSON)</div>
        <textarea
          className="form-input"
          rows={3}
          value={props.mvDimensionsJson}
          onChange={(e) => props.setMvDimensionsJson(e.target.value)}
        />
      </label>
      <label>
        <div>Measures (JSON)</div>
        <textarea className="form-input" rows={3} value={props.mvMeasuresJson} onChange={(e) => props.setMvMeasuresJson(e.target.value)} />
      </label>
      <label>
        <div>Grain (materialization dimensions, comma-separated)</div>
        <input className="form-input" value={props.mvGrainRaw} onChange={(e) => props.setMvGrainRaw(e.target.value)} />
      </label>
      <label>
        <div>Refresh interval (minutes, min 5)</div>
        <input className="form-input" type="number" min={5} value={props.mvInterval} onChange={(e) => props.setMvInterval(e.target.value)} />
      </label>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button type="button" className="btn btn-primary" onClick={props.onSave}>
          Save metric view
        </button>
        {props.onRefresh && (
          <button type="button" className="btn btn-secondary" onClick={props.onRefresh}>
            <RefreshCw size={14} /> Refresh
          </button>
        )}
        <button type="button" className="btn btn-ghost" onClick={props.onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}