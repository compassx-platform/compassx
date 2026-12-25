import { HelpCircle, MoreVertical, Plus } from 'lucide-react';

interface SectionRowProps {
  title: React.ReactNode;
  tooltip?: string;
  onPlus?: () => void;
  plusDisabled?: boolean;
  onKebab?: () => void;
  children: React.ReactNode;
  actionText?: string;
}

export default function SectionRow({
  title,
  tooltip,
  onPlus,
  plusDisabled = false,
  onKebab,
  children,
  actionText,
}: SectionRowProps) {
  return (
    <div className="dbx-widget-section">
      <div className="dbx-widget-section-head">
        <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
          <span className="dbx-widget-section-title">{title}</span>
          {tooltip && (
            <span title={tooltip} style={{ display: 'inline-flex', alignItems: 'center', color: '#9ca3af', cursor: 'help' }}>
              <HelpCircle size={12} />
            </span>
          )}
        </div>
        <div className="dbx-widget-section-actions">
          {actionText && (
            <button
              type="button"
              className="dbx-widget-link-btn"
              onClick={plusDisabled ? undefined : onPlus}
              disabled={plusDisabled}
            >
              {actionText}
            </button>
          )}
          {onKebab && (
            <button type="button" className="dbx-widget-icon-btn" onClick={onKebab} aria-label="Section options">
              <MoreVertical size={14} />
            </button>
          )}
          {onPlus && !actionText && (
            <button
              type="button"
              className="dbx-widget-icon-btn"
              onClick={plusDisabled ? undefined : onPlus}
              disabled={plusDisabled}
              title={plusDisabled ? 'Multiple series not supported for this chart type' : 'Add metric series'}
            >
              <Plus size={14} strokeWidth={2} />
            </button>
          )}
        </div>
      </div>
      {children}
    </div>
  );
}
