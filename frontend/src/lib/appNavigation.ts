import { useCallback, type ElementType } from 'react';
import { useLocation, useNavigate, useParams, type NavigateOptions, type To } from 'react-router-dom';
import { Activity, BookOpen, BookMarked, BrainCircuit, Briefcase, Cable, CheckSquare, Compass, Database, Hash, History, Home, LayoutDashboard, LayoutGrid, MessageSquare, Network, Newspaper, NotebookPen, Repeat, Settings, TerminalSquare, Warehouse, Zap } from 'lucide-react';

export const APP_IDS = ['platform', 'apps', 'portal', 'agentx'] as const;
export type AppId = (typeof APP_IDS)[number];

export const DEFAULT_APP_ID: AppId = 'platform';

const UNSCOPED_PREFIXES = ['/public', '/workspace'];
const LEGACY_APP_ID_ALIASES: Record<string, AppId> = {
  business: 'platform',
  business_center: 'platform',
};

export type NavItem = {
  to: string;
  icon: ElementType;
  label: string;
  end?: boolean;
};

export type NavGroup = {
  title?: string;
  items: NavItem[];
};

type AppDefinition = {
  id: AppId;
  label: string;
  defaultPath: string;
  navGroups: NavGroup[];
  navItems: NavItem[];
  allowedPrefixes: string[];
};

const PLATFORM_NAV_GROUPS: NavGroup[] = [
  {
    items: [
      { to: '/home', icon: Home, label: 'Home', end: true },
      { to: '/notebooks', icon: NotebookPen, label: 'Notebooks', end: false },
      { to: '/jobs', icon: Briefcase, label: 'Jobs', end: false },
      { to: '/dashboards', icon: LayoutDashboard, label: 'Dashboards', end: false },
    ],
  },
  {
    title: 'Data',
    items: [
      { to: '/data-catalog', icon: BookOpen, label: 'Data Catalog', end: false },
      { to: '/sql-warehouse/editor', icon: Database, label: 'SQL Editor', end: false },
      { to: '/sql-warehouse/warehouses', icon: Warehouse, label: 'SQL Warehouses', end: false },
      { to: '/sql-warehouse/history', icon: History, label: 'Query History', end: false },
    ],
  },
  {
    title: 'AI & Meaning',
    items: [
      { to: '/ai-gateway', icon: BrainCircuit, label: 'AI Gateway', end: false },
      { to: '/agent-runtime', icon: TerminalSquare, label: 'Agent Runtime', end: false },
      { to: '/ontology', icon: Network, label: 'Ontology', end: true },
      { to: '/ontology/manager', icon: BookMarked, label: 'Ontology Manager', end: true },
      { to: '/connections', icon: Cable, label: 'Connections', end: false },
    ],
  },
  {
    title: 'Infra',
    items: [
      { to: '/compute', icon: Zap, label: 'Compute', end: false },
      { to: '/monitoring', icon: Activity, label: 'Monitoring', end: false },
    ],
  },
];

const APPS_NAV_GROUPS: NavGroup[] = [
  {
    items: [
      { to: '/home', icon: LayoutGrid, label: 'Apps', end: true },
    ],
  },
];

const PORTAL_NAV_GROUPS: NavGroup[] = [
  {
    items: [
      { to: '/portal', icon: Compass, label: 'Portal', end: false },
    ],
  },
];

const AGENTX_NAV_GROUPS: NavGroup[] = [
  {
    items: [
      { to: '/home', icon: MessageSquare, label: 'Thread', end: true },
      { to: '/channels', icon: Hash, label: 'Channels', end: false },
      { to: '/tasks', icon: CheckSquare, label: 'Tasks', end: false },
      { to: '/briefs', icon: Newspaper, label: 'Briefs', end: false },
      { to: '/routines', icon: Repeat, label: 'Routines', end: false },
      { to: '/settings', icon: Settings, label: 'Settings', end: false },
    ],
  },
];

export const APP_DEFINITIONS: Record<AppId, AppDefinition> = {
  platform: {
    id: 'platform',
    label: 'Platform',
    defaultPath: '/home',
    navGroups: PLATFORM_NAV_GROUPS,
    navItems: PLATFORM_NAV_GROUPS.flatMap((g) => g.items),
    allowedPrefixes: [
      '/home',
      '/jobs',
      '/notebooks',
      '/agents',
      '/agent-runtime',
      '/voice-traces',
      '/ai-gateway',
      '/ontology',
      '/ontology/manager',
      '/topology',
      '/data-catalog',
      '/sql-warehouse',
      '/connections',
      '/ingestion',
      '/compute',
      '/monitoring',
      '/dashboards',
      '/icons',
      '/logo',
      '/brand-logo',
      '/design-system',
      '/settings',
      '/workspace-settings',
      '/previews',
    ],
  },
  apps: {
    id: 'apps',
    label: 'Apps',
    defaultPath: '/home',
    navGroups: APPS_NAV_GROUPS,
    navItems: APPS_NAV_GROUPS.flatMap((g) => g.items),
    allowedPrefixes: [
      '/home',
      '/apps',
      '/icons',
      '/logo',
      '/brand-logo',
      '/design-system',
      '/settings',
      '/workspace-settings',
      '/previews',
    ],
  },
  portal: {
    id: 'portal',
    label: 'Portal',
    defaultPath: '/home',
    navGroups: PORTAL_NAV_GROUPS,
    navItems: PORTAL_NAV_GROUPS.flatMap((g) => g.items),
    allowedPrefixes: [
      '/home',
      '/portal',
      '/app',
      '/dashboard',
      '/icons',
      '/logo',
      '/brand-logo',
      '/design-system',
      '/settings',
      '/workspace-settings',
      '/previews',
    ],
  },
  agentx: {
    id: 'agentx',
    label: 'AgentX',
    defaultPath: '/home',
    navGroups: AGENTX_NAV_GROUPS,
    navItems: AGENTX_NAV_GROUPS.flatMap((g) => g.items),
    allowedPrefixes: [
      '/home',
      '/channels',
      '/tasks',
      '/briefs',
      '/routines',
      '/settings',
      '/icons',
      '/logo',
      '/brand-logo',
      '/design-system',
      '/workspace-settings',
      '/previews',
    ],
  },
};

export function isAppId(value: string | undefined | null): value is AppId {
  return !!value && APP_IDS.includes(value as AppId);
}

export function normalizeAppId(value: string | undefined | null): AppId | null {
  if (isAppId(value)) return value;
  return value ? LEGACY_APP_ID_ALIASES[value] ?? null : null;
}

export function getDefaultPathForApp(appId: AppId): string {
  return APP_DEFINITIONS[appId].defaultPath;
}

export function getNavGroupsForApp(appId: AppId): NavGroup[] {
  return APP_DEFINITIONS[appId]?.navGroups ?? [];
}

export function getNavItemsForApp(appId: AppId): NavItem[] {
  return APP_DEFINITIONS[appId]?.navItems ?? [];
}

export function stripAppScope(pathname: string): string {
  const segments = pathname.split('/').filter(Boolean);
  if (!segments.length) return '/';
  // Strip /w/:slug/:appId prefix
  if (segments[0] === 'w' && segments.length >= 3) {
    const rest = segments.slice(3).join('/');
    return rest ? `/${rest}` : '/';
  }
  // Strip /:appId prefix (legacy)
  if (segments[0] === 'platform' || segments[0] === 'agentx' || segments[0] in LEGACY_APP_ID_ALIASES) {
    const rest = segments.slice(1).join('/');
    return rest ? `/${rest}` : '/';
  }
  return pathname.startsWith('/') ? pathname : `/${pathname}`;
}

export function isPathAllowedForApp(appId: AppId, pathname: string): boolean {
  const normalized = stripAppScope(pathname);
  if (normalized === '/') return false;
  return APP_DEFINITIONS[appId].allowedPrefixes.some(
    (prefix) => normalized === prefix || normalized.startsWith(`${prefix}/`) || normalized.startsWith(`${prefix}?`),
  );
}

const AGENTX_ONLY_PREFIXES = ['/channels', '/tasks', '/briefs', '/routines'];

export function isAgentXOnlyPath(pathname: string): boolean {
  const normalized = stripAppScope(pathname);
  return AGENTX_ONLY_PREFIXES.some(
    (prefix) => normalized === prefix || normalized.startsWith(`${prefix}/`),
  );
}

export function canAccessAgentX(
  me: { account_role?: string | null; is_account_admin?: boolean } | null | undefined,
  workspace: { is_account_admin?: boolean; current_user_role?: string } | null | undefined,
): boolean {
  const isAccountAdmin = Boolean(
    me?.account_role === 'account_admin' || me?.is_account_admin || workspace?.is_account_admin,
  );
  const role = workspace?.current_user_role;
  return Boolean(
    isAccountAdmin
    || role === 'workspace_admin'
    || role === 'admin'
    || role === 'workspace_developer',
  );
}

export function resolveAppSwitchPath(targetAppId: AppId, pathname: string, workspaceSlug?: string): string {
  const normalized = stripAppScope(pathname);
  const featurePath = isPathAllowedForApp(targetAppId, normalized)
    ? normalized
    : getDefaultPathForApp(targetAppId);
  if (workspaceSlug) {
    return `/w/${workspaceSlug}/${targetAppId}${featurePath}`;
  }
  return `/${targetAppId}${featurePath}`;
}

export function scopePath(appId: AppId, to: string, workspaceSlug?: string): string {
  if (!to) return workspaceSlug ? `/w/${workspaceSlug}/${appId}` : `/${appId}`;
  if (/^[a-zA-Z][a-zA-Z\d+\-.]*:/.test(to)) return to;
  if (UNSCOPED_PREFIXES.some((prefix) => to === prefix || to.startsWith(`${prefix}/`))) return to;
  if (to.startsWith('/')) {
    const normalized = stripAppScope(to);
    if (workspaceSlug) {
      return normalized === '/' ? `/w/${workspaceSlug}/${appId}` : `/w/${workspaceSlug}/${appId}${normalized}`;
    }
    return normalized === '/' ? `/${appId}` : `/${appId}${normalized}`;
  }
  return to;
}

/** Get workspace slug from current URL params (expects /w/:workspaceSlug/:appId/*) */
export function useCurrentWorkspaceSlug(): string | undefined {
  const { workspaceSlug } = useParams();
  return workspaceSlug;
}

export function useCurrentAppId(): AppId {
  const { appId } = useParams();
  return normalizeAppId(appId) ?? DEFAULT_APP_ID;
}

export function useScopedPath() {
  const appId = useCurrentAppId();
  const workspaceSlug = useCurrentWorkspaceSlug();
  return useCallback((to: string) => scopePath(appId, to, workspaceSlug), [appId, workspaceSlug]);
}

export function useScopedNavigate() {
  const navigate = useNavigate();
  const appId = useCurrentAppId();
  const workspaceSlug = useCurrentWorkspaceSlug();

  return useCallback(
    (to: To | number, options?: NavigateOptions) => {
      if (typeof to === 'number') {
        navigate(to);
        return;
      }
      if (typeof to === 'string') {
        navigate(scopePath(appId, to, workspaceSlug), options);
        return;
      }
      navigate(to, options);
    },
    [appId, workspaceSlug, navigate],
  );
}

export function useScopedLocationPath() {
  const location = useLocation();
  return stripAppScope(location.pathname);
}

