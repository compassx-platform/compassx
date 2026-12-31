import { Loader2, Newspaper } from 'lucide-react';
import { extractApiError } from '@/lib/toast';
import { useAgentXBriefs } from '../hooks/useAgentX';

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export default function AgentXBriefsPage() {
  const briefsQuery = useAgentXBriefs();
  const briefs = briefsQuery.data ?? [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ padding: '1rem 1.5rem 0.75rem' }}>
        <h1 className="page-title" style={{ margin: 0 }}>Briefs</h1>
        <p className="page-subtitle" style={{ marginTop: 2 }}>
          Morning briefs and later check-ins.
        </p>
      </div>

      {briefsQuery.isLoading && (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Loader2 size={18} className="spin" />
          <span style={{ color: 'var(--color-text-muted)' }}>Loading briefs…</span>
        </div>
      )}

      {!briefsQuery.isLoading && briefsQuery.error && (
        <div className="table-empty" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2rem' }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontWeight: 600 }}>Could not load briefs</div>
            <div style={{ color: 'var(--color-text-subtle)', marginTop: 4 }}>{extractApiError(briefsQuery.error)}</div>
          </div>
        </div>
      )}

      {!briefsQuery.isLoading && !briefsQuery.error && briefs.length === 0 && (
        <div
          className="table-empty"
          style={{
            flex: 1,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '4rem 1.5rem',
            textAlign: 'center',
          }}
        >
          <Newspaper size={40} style={{ opacity: 0.25, marginBottom: 8 }} />
          <div style={{ fontWeight: 600, fontSize: '1rem' }}>No briefs yet</div>
          <div style={{ color: 'var(--color-text-subtle)', marginTop: 4, maxWidth: 360 }}>
            Morning briefs and check-ins will appear here.
          </div>
        </div>
      )}

      {!briefsQuery.isLoading && !briefsQuery.error && briefs.length > 0 && (
        <div style={{ flex: 1, overflowY: 'auto', padding: '0 1.5rem 1.5rem' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxWidth: 780 }}>
            {briefs.map((brief) => (
              <article key={brief.id} className="glass" style={{ borderRadius: 10, padding: '0.9rem 1rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'center' }}>
                  <div style={{ fontWeight: 600 }}>
                    {brief.kind === 'check_in' ? 'Check-in' : 'Morning brief'}
                  </div>
                  <span className={`badge ${brief.status === 'failed' ? 'badge-high' : 'badge-open'}`}>
                    {brief.status}
                  </span>
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', marginTop: 4 }}>
                  {formatTime(brief.created_at)}
                </div>
                <div style={{ whiteSpace: 'pre-wrap', marginTop: 8, fontSize: '0.875rem', lineHeight: 1.5 }}>
                  {brief.body || 'No brief text.'}
                </div>
              </article>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
