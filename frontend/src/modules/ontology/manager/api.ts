/**
 * API client for workspace ontology context (domains, pages, metrics, suggestions).
 */

import api from '@/lib/api';

export type OntologyDomainStatus = 'draft' | 'published';

export interface OntologyDomain {
  id: string;
  parent_id: string | null;
  name: string;
  display_name: string;
  subtitle: string | null;
  description: string | null;
  status: OntologyDomainStatus;
  is_general: boolean;
  depth: number;
}

export interface OntologyPage {
  id: string;
  domain_id: string;
  title: string;
  description: string | null;
  body: string | null;
  synonyms: string[] | null;
  status: string;
  owner_id: string;
  certification?: CertificationStatus | null;
}

export interface OntologyHealth {
  finished_turns: number;
  retrieved: number;
  cited: number;
}

export type SuggestionAction = 'add_to_domain' | 'write_page' | 'review_domain';

export interface OntologySuggestion {
  action: SuggestionAction;
  asset_kind?: string;
  asset_id?: string;
  snippet_id?: string;
  domain_id?: string;
}

export interface MetricViewJoin {
  alias: string;
  catalog: string;
  schema: string;
  table: string;
  on_sql: string;
}

export interface MetricViewField {
  name: string;
  expr: string;
}

export interface OntologyMetricView {
  id: string;
  catalog_name: string;
  schema_name: string;
  name: string;
  description: string | null;
  source_catalog: string;
  source_schema: string;
  source_table: string;
  joins: MetricViewJoin[];
  filters: string | null;
  dimensions: MetricViewField[];
  measures: MetricViewField[];
  materialization_dimensions: string[];
  refresh_interval_minutes: number | null;
  last_refreshed_at: string | null;
  last_error: string | null;
  domain_id?: string | null;
}

export interface CreateMetricViewBody {
  catalog_name: string;
  schema_name: string;
  name: string;
  description?: string;
  source_catalog: string;
  source_schema: string;
  source_table: string;
  joins?: MetricViewJoin[];
  filters?: string;
  dimensions?: MetricViewField[];
  measures?: MetricViewField[];
  materialization_dimensions?: string[];
  refresh_interval_minutes?: number;
  domain_id?: string | null;
}

export type CertificationStatus = 'certified' | 'deprecated' | 'none';
export type CertificationKind =
  | 'table'
  | 'dashboard'
  | 'notebook'
  | 'query'
  | 'agent'
  | 'metric_view'
  | 'page';

export async function fetchDomains(): Promise<OntologyDomain[]> {
  const res = await api.get<OntologyDomain[]>('/ontology/domains');
  return res.data;
}

export async function createDomain(body: { name: string; parent_id?: string | null }): Promise<OntologyDomain> {
  const res = await api.post<OntologyDomain>('/ontology/domains', {
    name: body.name,
    parent_id: body.parent_id ?? null,
  });
  return res.data;
}

export async function publishDomain(domainId: string): Promise<OntologyDomain> {
  const res = await api.post<OntologyDomain>(`/ontology/domains/${encodeURIComponent(domainId)}/publish`);
  return res.data;
}

export async function addDomainAsset(
  domainId: string,
  body: { asset_kind: string; asset_id: string },
): Promise<unknown> {
  const res = await api.post(`/ontology/domains/${encodeURIComponent(domainId)}/assets`, body);
  return res.data;
}

export async function fetchPages(): Promise<OntologyPage[]> {
  const res = await api.get<OntologyPage[]>('/ontology/pages');
  return res.data;
}

export async function createPage(body: {
  domain_id: string;
  title: string;
  description?: string | null;
  body?: string | null;
  synonyms?: string[] | null;
}): Promise<OntologyPage> {
  const res = await api.post<OntologyPage>('/ontology/pages', body);
  return res.data;
}

export async function addPageAsset(
  pageId: string,
  body: {
    role: 'related' | 'source';
    asset_kind: string;
    asset_id?: string | null;
    external_url?: string | null;
  },
): Promise<unknown> {
  const res = await api.post(`/ontology/pages/${encodeURIComponent(pageId)}/assets`, body);
  return res.data;
}

export async function publishPage(pageId: string): Promise<OntologyPage> {
  const res = await api.post<OntologyPage>(`/ontology/pages/${encodeURIComponent(pageId)}/publish`);
  return res.data;
}

export async function fetchHealth(domainId?: string | null): Promise<OntologyHealth> {
  const res = await api.get<OntologyHealth>('/ontology/health', {
    params: domainId ? { domain_id: domainId } : {},
  });
  return res.data;
}

export async function fetchSuggestions(): Promise<OntologySuggestion[]> {
  const res = await api.get<OntologySuggestion[]>('/ontology/suggestions');
  return res.data;
}

export async function fetchMetricViews(): Promise<OntologyMetricView[]> {
  const res = await api.get<OntologyMetricView[]>('/ontology/metric-views');
  return res.data;
}

export async function createMetricView(body: CreateMetricViewBody): Promise<OntologyMetricView> {
  const res = await api.post<OntologyMetricView>('/ontology/metric-views', body);
  return res.data;
}

export async function refreshMetricView(viewId: string): Promise<void> {
  await api.post(`/ontology/metric-views/${encodeURIComponent(viewId)}/refresh`);
}

export async function setCertification(body: {
  kind: CertificationKind;
  asset_id: string;
  status: CertificationStatus;
  domain_ids: string[];
}): Promise<void> {
  await api.put('/ontology/certifications', body);
}