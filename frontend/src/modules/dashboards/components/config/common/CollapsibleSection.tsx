import { useState } from 'react';

interface CollapsibleSectionProps {
  title: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
}

export default function CollapsibleSection({
  title,
  defaultOpen = false,
  children,
}: CollapsibleSectionProps) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="dbx-widget-section">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="dbx-widget-filters-toggle"
        style={{ padding: 0 }}
      >
        {title}
        <span style={{ opacity: 0.45, fontSize: '0.7rem' }}>{open ? '▴' : '▾'}</span>
      </button>
      {open && <div style={{ paddingTop: 8 }}>{children}</div>}
    </div>
  );
}
