import api from '@/lib/api';

export interface CatalogPageAsset {
  id: string;
  page_id: string;
  role: 'related' | 'source';
  asset_kind: string;
  asset_id: string | null;
  external_url: string | null;
}

export interface CatalogPage {
  id: string;
  catalog_name: string;
  schema_name: string;
  name: string;
  title: string;
  description: string | null;
  body: string | null;
  synonyms: string[];
  status: 'draft' | 'published';
  owner: string;
  created_by: string;
  published_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  assets?: CatalogPageAsset[];
}

const base = (catalog: string, schema: string) =>
  `/catalog/catalogs/${encodeURIComponent(catalog)}/schemas/${encodeURIComponent(schema)}/pages`;

export const catalogPageApi = {
  list: (catalog: string, schema: string) =>
    api.get<CatalogPage[]>(base(catalog, schema)).then((r) => r.data),
  get: (catalog: string, schema: string, name: string) =>
    api.get<CatalogPage>(`${base(catalog, schema)}/${encodeURIComponent(name)}`).then((r) => r.data),
  create: (
    catalog: string,
    schema: string,
    body: {
      name?: string;
      title: string;
      description?: string | null;
      body?: string | null;
      synonyms?: string[] | null;
    },
  ) => api.post<CatalogPage>(base(catalog, schema), body).then((r) => r.data),
  update: (
    catalog: string,
    schema: string,
    name: string,
    body: {
      title?: string;
      description?: string | null;
      body?: string | null;
      synonyms?: string[] | null;
    },
  ) => api.put<CatalogPage>(`${base(catalog, schema)}/${encodeURIComponent(name)}`, body).then((r) => r.data),
  publish: (catalog: string, schema: string, name: string) =>
    api.post<CatalogPage>(`${base(catalog, schema)}/${encodeURIComponent(name)}/publish`).then((r) => r.data),
  unpublish: (catalog: string, schema: string, name: string) =>
    api.post<CatalogPage>(`${base(catalog, schema)}/${encodeURIComponent(name)}/unpublish`).then((r) => r.data),
  addAsset: (
    catalog: string,
    schema: string,
    name: string,
    body: {
      role: 'related' | 'source';
      asset_kind: string;
      asset_id?: string | null;
      external_url?: string | null;
    },
  ) =>
    api
      .post<CatalogPageAsset>(`${base(catalog, schema)}/${encodeURIComponent(name)}/assets`, body)
      .then((r) => r.data),
  remove: (catalog: string, schema: string, name: string) =>
    api.delete(`${base(catalog, schema)}/${encodeURIComponent(name)}`),
};
