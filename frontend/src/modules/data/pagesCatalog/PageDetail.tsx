import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { PageTabs } from '@/components/common/PageTabs';
import { PermissionsPanel, useMyPrivileges } from '@/modules/governance';
import { catalogPageApi } from './pageApi';

export function PageDetail({
  catalog,
  schema,
  name,
}: {
  catalog: string;
  schema: string;
  name: string;
}) {
  const qc = useQueryClient();
  const [tab, setTab] = useState('overview');
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [body, setBody] = useState('');
  const [synonymsRaw, setSynonymsRaw] = useState('');
  const [assetRole, setAssetRole] = useState<'related' | 'source'>('related');
  const [assetKind, setAssetKind] = useState('table');
  const [assetId, setAssetId] = useState('');
  const [assetUrl, setAssetUrl] = useState('');

  const pageQuery = useQuery({
    queryKey: ['uc-page', catalog, schema, name],
    queryFn: () => catalogPageApi.get(catalog, schema, name),
  });
  const privileges = useMyPrivileges('page', `${catalog}.${schema}.${name}`);
  const canEdit = privileges.has('EDIT') || privileges.has('MANAGE') || privileges.isOwner;
  const canManage = privileges.has('MANAGE') || privileges.isOwner;

  const page = pageQuery.data;

  useEffect(() => {
    if (!page) return;
    setTitle(page.title);
    setDescription(page.description || '');
    setBody(page.body || '');
    setSynonymsRaw((page.synonyms || []).join('\n'));
  }, [page]);

  const saveMut = useMutation({
    mutationFn: () =>
      catalogPageApi.update(catalog, schema, name, {
        title,
            description: description,
            body: body,
        synonyms: synonymsRaw
          .split(/\n|,/)
          .map((item) => item.trim())
          .filter(Boolean),
      }),
    onSuccess: () => {
      setEditing(false);
      qc.invalidateQueries({ queryKey: ['uc-page', catalog, schema, name] });
      qc.invalidateQueries({ queryKey: ['uc-schema-pages', catalog, schema] });
    },
  });
  const publishMut = useMutation({
    mutationFn: () => catalogPageApi.publish(catalog, schema, name),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['uc-page', catalog, schema, name] });
      qc.invalidateQueries({ queryKey: ['uc-schema-pages', catalog, schema] });
    },
  });
  const unpublishMut = useMutation({
    mutationFn: () => catalogPageApi.unpublish(catalog, schema, name),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['uc-page', catalog, schema, name] });
      qc.invalidateQueries({ queryKey: ['uc-schema-pages', catalog, schema] });
    },
  });
  const assetMut = useMutation({
    mutationFn: () =>
      catalogPageApi.addAsset(catalog, schema, name, {
        role: assetRole,
        asset_kind: assetKind,
        asset_id: assetId || null,
        external_url: assetUrl || null,
      }),
    onSuccess: () => {
      setAssetId('');
      setAssetUrl('');
      qc.invalidateQueries({ queryKey: ['uc-page', catalog, schema, name] });
    },
  });

  if (pageQuery.isLoading) return <div className="uc-empty-state"><p>Loading page...</p></div>;
  if (!page) return <div className="uc-empty-state"><p>Failed to load page.</p></div>;

  return (
    <div className="uc-panel">
      <div className="uc-hero">
        <div>
          <div className="uc-hero-kicker">Page</div>
          <h1>{page.title}</h1>
          <div className="uc-hero-sub">{catalog}.{schema}.{name}</div>
        </div>
        <div className="uc-hero-actions">
          {canManage && page.status === 'draft' && (
            <button type="button" className="btn-primary" onClick={() => publishMut.mutate()}>
              Publish
            </button>
          )}
          {canManage && page.status === 'published' && (
            <button type="button" className="btn-outline" onClick={() => unpublishMut.mutate()}>
              Unpublish
            </button>
          )}
          {canEdit && (
            <button
              type="button"
              className="btn-outline"
              onClick={() => {
                setEditing(true);
                setTab('body');
              }}
            >
              Edit
            </button>
          )}
        </div>
      </div>

      <PageTabs
        tabs={[
          { value: 'overview', label: 'Overview' },
          { value: 'body', label: 'Body' },
          { value: 'assets', label: 'Assets' },
          { value: 'permissions', label: 'Permissions' },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === 'overview' && (
        <div className="uc-tab-content">
          <div className="uc-key-values">
            <div><span>Owner</span><strong>{page.owner}</strong></div>
            <div><span>Status</span><strong>{page.status}</strong></div>
            <div><span>Published</span><strong>{page.published_at || '—'}</strong></div>
          </div>
          {page.description && <p>{page.description}</p>}
          {(page.synonyms || []).length > 0 && (
            <p>Synonyms: {(page.synonyms || []).join(', ')}</p>
          )}
        </div>
      )}

      {tab === 'body' && (
        <div className="uc-tab-content">
          {editing ? (
            <>
              <label>
                Title
                <input className="form-input" value={title} onChange={(e) => setTitle(e.target.value)} />
              </label>
              <label>
                Description
                <input className="form-input" value={description} onChange={(e) => setDescription(e.target.value)} />
              </label>
              <label>
                Synonyms
                <textarea className="form-input" rows={3} value={synonymsRaw} onChange={(e) => setSynonymsRaw(e.target.value)} />
              </label>
              <label>
                Body
                <textarea
                  className="form-input"
                  rows={18}
                  style={{ width: '100%', fontFamily: 'monospace' }}
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                />
              </label>
              <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                <button type="button" className="btn-primary" onClick={() => saveMut.mutate()}>Save</button>
                <button type="button" className="btn-outline" onClick={() => setEditing(false)}>Cancel</button>
              </div>
              {saveMut.isError && <p style={{ color: 'var(--color-danger)' }}>Could not save the page.</p>}
            </>
          ) : (
            <pre style={{ whiteSpace: 'pre-wrap' }}>{page.body || 'No body yet.'}</pre>
          )}
        </div>
      )}

      {tab === 'assets' && (
        <div className="uc-tab-content">
          <ul>
            {(page.assets || []).map((asset) => (
              <li key={asset.id}>
                {asset.role}: {asset.asset_kind} {asset.asset_id || asset.external_url || ''}
              </li>
            ))}
          </ul>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
            <select className="form-input" value={assetRole} onChange={(e) => setAssetRole(e.target.value as 'related' | 'source')}>
              <option value="related">related</option>
              <option value="source">source</option>
            </select>
            <input className="form-input" value={assetKind} onChange={(e) => setAssetKind(e.target.value)} placeholder="asset kind" />
            <input className="form-input" value={assetId} onChange={(e) => setAssetId(e.target.value)} placeholder="asset id" />
            <input className="form-input" value={assetUrl} onChange={(e) => setAssetUrl(e.target.value)} placeholder="external url" />
            {canEdit && (
              <button type="button" className="btn-outline" onClick={() => assetMut.mutate()}>Add asset</button>
            )}
          </div>
        </div>
      )}

      {tab === 'permissions' && (
        <PermissionsPanel securableType="page" name={`${catalog}.${schema}.${name}`} />
      )}
    </div>
  );
}
