import api from '@/lib/api';

export interface MetricViewField {
  name: string;
  expr: string;
  comment?: string | null;
  display_name?: string | null;
}

export interface MetricView {
  id: string;
  catalog_name: string;
  schema_name: string;
  name: string;
  description: string | null;
  yaml_definition: string;
  compiled_ok: boolean;
  compile_error: string | null;
  last_refreshed_at: string | null;
  last_refresh_error: string | null;
  owner: string;
  fields: MetricViewField[];
  measures: MetricViewField[];
  source: string | null;
}

const base = (catalog: string, schema: string) =>
  `/catalog/catalogs/${encodeURIComponent(catalog)}/schemas/${encodeURIComponent(schema)}/metric-views`;

export const metricViewApi = {
  list: (catalog: string, schema: string) =>
    api.get<MetricView[]>(base(catalog, schema)).then((r) => r.data),
  get: (catalog: string, schema: string, name: string) =>
    api.get<MetricView>(`${base(catalog, schema)}/${encodeURIComponent(name)}`).then((r) => r.data),
  create: (
    catalog: string,
    schema: string,
    body: {
      name: string;
      yaml_definition?: string;
      source_catalog?: string;
      source_schema?: string;
      source_table?: string;
    },
  ) => api.post<MetricView>(base(catalog, schema), body).then((r) => r.data),
  update: (catalog: string, schema: string, name: string, yaml_definition: string) =>
    api.put<MetricView>(`${base(catalog, schema)}/${encodeURIComponent(name)}`, { yaml_definition }).then((r) => r.data),
  remove: (catalog: string, schema: string, name: string) =>
    api.delete(`${base(catalog, schema)}/${encodeURIComponent(name)}`),
  lineage: (catalog: string, schema: string, name: string) =>
    api.get<{ sources: Array<{ catalog: string; schema: string; name: string }>; downstream: unknown[] }>(
      `${base(catalog, schema)}/${encodeURIComponent(name)}/lineage`,
    ).then((r) => r.data),
  refresh: (catalog: string, schema: string, name: string) =>
    api.post<MetricView>(`${base(catalog, schema)}/${encodeURIComponent(name)}/refresh`).then((r) => r.data),
};
