import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { PageTabs } from '@/components/common/PageTabs';
import { PermissionsPanel } from '@/modules/governance';
import { metricViewApi } from './metricViewApi';

export function MetricViewDetail({
  catalog,
  schema,
  name,
  onQuery,
}: {
  catalog: string;
  schema: string;
  name: string;
  onQuery: (sql: string) => void;
}) {
  const qc = useQueryClient();
  const [tab, setTab] = useState('overview');
  const [editing, setEditing] = useState(false);
  const [yaml, setYaml] = useState('');
  const [novaPrompt, setNovaPrompt] = useState('');
  const viewQuery = useQuery({
    queryKey: ['uc-metric-view', catalog, schema, name],
    queryFn: () => metricViewApi.get(catalog, schema, name),
  });
  const lineageQuery = useQuery({
    queryKey: ['uc-metric-view-lineage', catalog, schema, name],
    queryFn: () => metricViewApi.lineage(catalog, schema, name),
    enabled: tab === 'lineage',
  });
  const saveMut = useMutation({
    mutationFn: () => metricViewApi.update(catalog, schema, name, yaml),
    onSuccess: () => {
      setEditing(false);
      qc.invalidateQueries({ queryKey: ['uc-metric-view', catalog, schema, name] });
    },
  });
  const refreshMut = useMutation({
    mutationFn: () => metricViewApi.refresh(catalog, schema, name),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['uc-metric-view', catalog, schema, name] }),
  });

  const view = viewQuery.data;
  if (viewQuery.isLoading) return <div className="uc-empty-state"><p>Loading metric view...</p></div>;
  if (!view) return <div className="uc-empty-state"><p>Failed to load metric view.</p></div>;

  const starterField = view.fields[0]?.name || 'field_name';
  const starterMeasure = view.measures[0]?.name || 'measure_name';
  const starter = `SELECT ${starterField}, MEASURE(${starterMeasure})\nFROM ${catalog}.${schema}.${name}\nGROUP BY ALL`;

  return (
    <div className="uc-panel">
      <div className="uc-hero">
        <div>
          <div className="uc-hero-kicker">Metric view</div>
          <h1>{view.name}</h1>
          <div className="uc-hero-sub">{catalog}.{schema}.{name}</div>
        </div>
        <div className="uc-hero-actions">
          <button type="button" className="btn-outline" onClick={() => onQuery(starter)}>Query</button>
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              setYaml(view.yaml_definition);
              setEditing(true);
              setTab('yaml');
            }}
          >
            Edit
          </button>
        </div>
      </div>

      <PageTabs
        tabs={[
          { value: 'overview', label: 'Overview' },
          { value: 'fields', label: 'Fields and measures' },
          { value: 'yaml', label: 'YAML' },
          { value: 'permissions', label: 'Permissions' },
          { value: 'lineage', label: 'Lineage' },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === 'overview' && (
        <div className="uc-tab-content">
          <div className="uc-key-values">
            <div><span>Owner</span><strong>{view.owner}</strong></div>
            <div><span>Source</span><strong>{view.source || '—'}</strong></div>
            <div><span>Compile</span><strong>{view.compiled_ok ? 'Ready' : view.compile_error || 'Failed'}</strong></div>
            <div><span>Last refresh</span><strong>{view.last_refreshed_at || '—'}</strong></div>
          </div>
          {view.description && <p>{view.description}</p>}
          <button type="button" className="btn-outline" onClick={() => refreshMut.mutate()}>Refresh pre-aggregations</button>
        </div>
      )}

      {tab === 'fields' && (
        <div className="uc-tab-content">
          <h3>Fields</h3>
          <ul>{view.fields.map((field) => <li key={field.name}><strong>{field.name}</strong> — {field.expr}</li>)}</ul>
          <h3>Measures</h3>
          <ul>{view.measures.map((measure) => <li key={measure.name}><strong>{measure.name}</strong> — {measure.expr}</li>)}</ul>
        </div>
      )}

      {tab === 'yaml' && (
        <div className="uc-tab-content">
          {editing ? (
            <>
              <textarea
                className="form-input"
                rows={22}
                style={{ width: '100%', fontFamily: 'monospace' }}
                value={yaml}
                onChange={(e) => setYaml(e.target.value)}
              />
              <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                <button type="button" className="btn-primary" onClick={() => saveMut.mutate()}>Save</button>
                <button type="button" className="btn-outline" onClick={() => setEditing(false)}>Cancel</button>
              </div>
              {saveMut.isError && <p style={{ color: 'var(--color-danger)' }}>Could not save the metric view.</p>}
              <div style={{ marginTop: 16 }}>
                <div style={{ fontSize: 12, marginBottom: 4 }}>Ask Nova to draft a change</div>
                <textarea
                  className="form-input"
                  rows={3}
                  style={{ width: '100%' }}
                  value={novaPrompt}
                  onChange={(e) => setNovaPrompt(e.target.value)}
                  placeholder="Add a total revenue measure"
                />
                <p style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>
                  Nova drafts YAML in chat. Paste the confirmed YAML here and save.
                </p>
              </div>
            </>
          ) : (
            <pre style={{ whiteSpace: 'pre-wrap' }}>{view.yaml_definition}</pre>
          )}
        </div>
      )}

      {tab === 'permissions' && (
        <PermissionsPanel securableType="metric_view" name={`${catalog}.${schema}.${name}`} />
      )}

      {tab === 'lineage' && (
        <div className="uc-tab-content">
          <h3>Sources</h3>
          <ul>
            {(lineageQuery.data?.sources || []).map((source) => (
              <li key={`${source.catalog}.${source.schema}.${source.name}`}>
                {source.catalog}.{source.schema}.{source.name}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
