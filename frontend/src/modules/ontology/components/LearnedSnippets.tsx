import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { fetchLearnedSnippets, type LearnedSnippet } from '../api/ontologyApi';

const KIND_LABEL: Record<string, string> = {
  table: 'Table',
  query: 'Query',
  dashboard: 'Dashboard',
  notebook: 'Notebook',
};

function relativeTime(iso: string | null): string {
  if (!iso) return 'updated unknown';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return 'updated unknown';
  const minutes = Math.round((Date.now() - then) / 60000);
  if (minutes < 1) return 'updated just now';
  if (minutes < 60) return `updated ${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `updated ${hours}h ago`;
  return `updated ${Math.round(hours / 24)}d ago`;
}

function preview(body: string): string {
  return body.length > 500 ? body.slice(0, 500) : body;
}

export function LearnedSnippets({
  onSelectNode,
}: {
  onSelectNode: (nodeId: string) => void;
}) {
  const [filter, setFilter] = useState('');
  const [expanded, setExpanded] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ['ontology-snippets', filter.trim()],
    queryFn: () => fetchLearnedSnippets(filter),
  });

  const rows = query.data ?? [];
  const emptyMessage = filter.trim()
    ? 'No snippets match.'
    : 'Learned knowledge appears after the next rebuild.';

  return (
    <aside className="ontology-learned" aria-label="Learned">
      <div className="ontology-learned-header">Learned</div>
      <input
        className="ontology-learned-filter"
        value={filter}
        onChange={(event) => setFilter(event.target.value)}
        placeholder="Filter snippets"
        aria-label="Filter snippets"
      />
      {query.isLoading && <div className="ontology-learned-empty">Loading learned knowledge…</div>}
      {query.isError && <div className="ontology-learned-empty">Learned knowledge could not be loaded.</div>}
      {!query.isLoading && !query.isError && rows.length === 0 && (
        <div className="ontology-learned-empty">{emptyMessage}</div>
      )}
      <div className="ontology-learned-list">
        {rows.map((row) => (
          <SnippetRow
            key={`${row.asset_kind}:${row.full_name}`}
            row={row}
            open={expanded === `${row.asset_kind}:${row.full_name}`}
            onToggle={() => {
              const id = `${row.asset_kind}:${row.full_name}`;
              setExpanded((current) => (current === id ? null : id));
              if (row.linked_node_id) onSelectNode(row.linked_node_id);
            }}
          />
        ))}
      </div>
    </aside>
  );
}

function SnippetRow({
  row,
  open,
  onToggle,
}: {
  row: LearnedSnippet;
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <button type="button" className="ontology-learned-row" onClick={onToggle}>
      <div className="ontology-learned-title">{row.title}</div>
      <div className="ontology-learned-meta">
        <span>{KIND_LABEL[row.asset_kind] || row.asset_kind}</span>
        <span>{row.open_count} opens</span>
        <span>{relativeTime(row.source_updated_at)}</span>
        {row.defined_in_graph && <span>Defined in the graph</span>}
      </div>
      <div className="ontology-learned-body">{open ? row.body : preview(row.body)}</div>
      {open && <div className="ontology-learned-path">{row.full_name}</div>}
    </button>
  );
}
