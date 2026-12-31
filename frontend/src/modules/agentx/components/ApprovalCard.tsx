import { Shield } from 'lucide-react';
import type { AgentXApproval } from '../lib/agentxTypes';

interface ApprovalCardProps {
  approval: Pick<AgentXApproval, 'id' | 'action' | 'target' | 'summary' | 'status'>;
  busy?: boolean;
  onApprove?: (approvalId: string) => void;
  onDeny?: (approvalId: string) => void;
}

export default function ApprovalCard({ approval, busy = false, onApprove, onDeny }: ApprovalCardProps) {
  const pending = approval.status === 'pending';

  return (
    <div
      className="glass"
      style={{
        borderRadius: 12,
        padding: '0.85rem 1rem',
        display: 'flex',
        flexDirection: 'column',
        gap: 8,
        maxWidth: 560,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <Shield size={15} style={{ color: 'var(--color-primary)', flexShrink: 0 }} />
        <div style={{ fontWeight: 600, fontSize: '0.875rem' }}>Approval needed</div>
        <span className={`badge ${pending ? 'badge-open' : 'badge-closed'}`}>{approval.status}</span>
      </div>
      <div style={{ fontSize: '0.8125rem', color: 'var(--color-text)' }}>{approval.summary}</div>
      <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>
        {approval.action}
        {approval.target ? ` · ${approval.target}` : ''}
      </div>
      {pending && (
        <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
          <button
            type="button"
            className="btn-primary"
            disabled={busy}
            onClick={() => onApprove?.(approval.id)}
          >
            Approve
          </button>
          <button
            type="button"
            className="btn-outline"
            disabled={busy}
            onClick={() => onDeny?.(approval.id)}
          >
            Deny
          </button>
        </div>
      )}
    </div>
  );
}
