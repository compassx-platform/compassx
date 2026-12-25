import { useState } from 'react';
import type { VisualizationConfigProps } from '../types';
import SectionRow from '../common/SectionRow';
import FieldPill from '../common/FieldPill';
import Select from '../common/Select';
import FieldRow from '../common/FieldRow';
import AxisConfigPopover from '../common/AxisConfigPopover';
import ColumnPickerPopover from '../common/ColumnPickerPopover';
import TableHeaderStylePopover from '../common/TableHeaderStylePopover';
import CollapsibleSection from '../common/CollapsibleSection';

export default function TableConfigSection({
  config,
  fieldOptions,
  getFieldType,
  patch,
  patchAxis,
}: VisualizationConfigProps) {
  const [showColumnPicker, setShowColumnPicker] = useState(false);
  const [showHeaderStylePopover, setShowHeaderStylePopover] = useState(false);
  const [showSortPicker, setShowSortPicker] = useState(false);
  const [openSeriesPopover, setOpenSeriesPopover] = useState<string | null>(null);

  const selectedColumns = (config.yFields && config.yFields.length > 0)
    ? config.yFields
    : fieldOptions.map((o) => o.value);

  function setColumns(cols: string[]) {
    patch({ yFields: cols });
  }

  return (
    <>
      <div style={{ position: 'relative' }}>
        <SectionRow
          title="Columns"
          onPlus={() => setShowColumnPicker(!showColumnPicker)}
          onKebab={() => setShowHeaderStylePopover(!showHeaderStylePopover)}
        >
          {selectedColumns.map((col, idx) => {
            const seriesTitleVal = config.seriesTitles?.find((st) => st.field === col)?.title;
            return (
              <FieldPill
                key={`${col}-${idx}`}
                name={col}
                type={getFieldType(col)}
                displayName={seriesTitleVal ?? col}
                onClick={() =>
                  setOpenSeriesPopover(openSeriesPopover === `table_${col}` ? null : `table_${col}`)
                }
                onRemove={() => {
                  setColumns(selectedColumns.filter((c) => c !== col));
                  if (openSeriesPopover === `table_${col}`) setOpenSeriesPopover(null);
                }}
              />
            );
          })}
        </SectionRow>

        {showHeaderStylePopover && (
          <TableHeaderStylePopover
            config={config}
            onPatch={patch}
            onClose={() => setShowHeaderStylePopover(false)}
          />
        )}

        {showColumnPicker && (
          <ColumnPickerPopover
            allColumns={fieldOptions.map((o) => ({ value: o.value, label: o.label, type: getFieldType(o.value) }))}
            selectedColumns={selectedColumns}
            onChange={setColumns}
            onClose={() => setShowColumnPicker(false)}
          />
        )}

        {selectedColumns.map((col) => {
          const seriesTitleVal = config.seriesTitles?.find((st) => st.field === col)?.title;
          return openSeriesPopover === `table_${col}` ? (
            <AxisConfigPopover
              key={col}
              fieldName={col}
              fieldType={getFieldType(col)}
              axisConfig={config.yAxis}
              seriesTitle={seriesTitleVal}
              onUpdateSeriesTitle={(title) => {
                const current = config.seriesTitles ? [...config.seriesTitles] : [];
                const idx = current.findIndex((st) => st.field === col);
                if (idx >= 0) {
                  current[idx] = { field: col, title };
                } else {
                  current.push({ field: col, title });
                }
                patch({ seriesTitles: current });
              }}
              onUpdate={(updated) => patchAxis('yAxis', updated)}
              onClose={() => setOpenSeriesPopover(null)}
            />
          ) : null;
        })}
      </div>

      <SectionRow
        title="Row order"
        onPlus={() => setShowSortPicker(!showSortPicker)}
      >
        {config.xAxis?.sortByField ? (
          <FieldPill
            name={config.xAxis.sortByField}
            type={getFieldType(config.xAxis.sortByField)}
            sortOrder={config.xAxis.sortByOrder ?? 'asc'}
            onSortToggle={() =>
              patchAxis('xAxis', {
                sortByOrder: (config.xAxis?.sortByOrder ?? 'asc') === 'asc' ? 'desc' : 'asc',
              })
            }
            onRemove={() => patchAxis('xAxis', { sortByField: '', sortByOrder: 'asc' })}
          />
        ) : showSortPicker ? (
          <Select
            value=""
            onChange={(v) => {
              if (v) {
                patchAxis('xAxis', { sortByField: v, sortByOrder: 'asc' });
                setShowSortPicker(false);
              }
            }}
            options={fieldOptions}
            placeholder="Add field..."
          />
        ) : null}
      </SectionRow>

      <CollapsibleSection title="Table settings">
        <FieldRow label="Rows per page">
          <Select
            value={String(config.pageSize ?? 25)}
            onChange={(v) => patch({ pageSize: Number(v) })}
            options={[
              { value: '10', label: '10 rows' },
              { value: '25', label: '25 rows' },
              { value: '50', label: '50 rows' },
              { value: '100', label: '100 rows' },
              { value: '500', label: '500 rows (Max)' },
            ]}
          />
        </FieldRow>
        <div className="dbx-widget-table-toggles">
          <label className="dbx-widget-check">
            <input
              type="checkbox"
              checked={config.showSearch ?? true}
              onChange={(e) => patch({ showSearch: e.target.checked })}
            />
            Show search bar
          </label>
          <label className="dbx-widget-check">
            <input
              type="checkbox"
              checked={config.wrapText ?? false}
              onChange={(e) => patch({ wrapText: e.target.checked })}
            />
            Wrap cell text
          </label>
          <label className="dbx-widget-check">
            <input
              type="checkbox"
              checked={config.showRowNumbers ?? false}
              onChange={(e) => patch({ showRowNumbers: e.target.checked })}
            />
            Show row numbers
          </label>
        </div>
      </CollapsibleSection>
    </>
  );
}
