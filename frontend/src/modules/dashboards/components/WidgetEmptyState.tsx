import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';

interface Props {
  widgetId: string;
  message: string;
}

export default function WidgetEmptyState({ widgetId, message }: Props) {
  const { editMode, setSelectedWidget } = useDashboardStore();

  return (
    <div className="dbx-widget-empty">
      <p>{message}</p>
      {editMode && (
        <button
          type="button"
          className="dbx-widget-empty-link"
          onClick={(e) => {
            e.stopPropagation();
            setSelectedWidget(widgetId);
          }}
        >
          Open configuration
        </button>
      )}
    </div>
  );
}
