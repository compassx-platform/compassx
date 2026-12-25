import { Calendar, Hash, Type } from 'lucide-react';

interface FieldPillProps {
  name: string;
  type?: string;
  transform?: string;
  displayName?: string;
  sortOrder?: 'asc' | 'desc';
  onSortToggle?: () => void;
  onClick?: () => void;
  onRemove: () => void;
}

function FieldTypeIcon({ type, name }: { type?: string; name?: string }) {
  const normalized = (type || '').toLowerCase();
  const fieldName = (name || '').toLowerCase();
  if (
    ['date', 'datetime', 'timestamp'].includes(normalized) ||
    normalized.includes('time') ||
    fieldName.includes('date') ||
    fieldName.includes('time')
  ) {
    return <Calendar size={13} />;
  }
  if (['integer', 'int', 'long', 'bigint'].includes(normalized)) {
    return <Hash size={13} />;
  }
  if (['float', 'number', 'double', 'decimal'].includes(normalized)) {
    return <span className="dbx-widget-pill-type">1.2</span>;
  }
  if (['string', 'text', 'varchar'].includes(normalized) || !normalized) {
    return <span className="dbx-widget-pill-type">Abc</span>;
  }
  return <Type size={13} />;
}

export default function FieldPill({
  name,
  type = 'string',
  displayName,
  sortOrder,
  onSortToggle,
  onClick,
  onRemove,
}: FieldPillProps) {
  const displayLabel = displayName || name;

  return (
    <div
      className="dbx-widget-pill"
      onClick={onClick}
      title={onClick ? 'Click to configure options' : undefined}
      style={{ cursor: onClick ? 'pointer' : 'default' }}
    >
      <div className="dbx-widget-pill-main">
        <span className="dbx-widget-pill-icon">
          <FieldTypeIcon type={type} name={name} />
        </span>
        <span className="dbx-widget-pill-label">{displayLabel}</span>
      </div>
      <div className="dbx-widget-pill-actions">
        {onSortToggle && (
          <button
            type="button"
            className="dbx-widget-pill-sort"
            onClick={(e) => {
              e.stopPropagation();
              onSortToggle();
            }}
            title={sortOrder === 'desc' ? 'Sort descending' : 'Sort ascending'}
          >
            {sortOrder === 'desc' ? '↓' : '↑'}
          </button>
        )}
        <button
          type="button"
          className="dbx-widget-pill-remove"
          onClick={(e) => {
            e.stopPropagation();
            onRemove();
          }}
          title="Remove field"
        >
          —
        </button>
      </div>
    </div>
  );
}
