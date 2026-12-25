/**
 * Databricks-style permission levels for workspace objects.
 *
 * Unity Catalog objects (catalog, schema, table, volume) keep the privilege
 * checklist. Everything else is offered as a short level — Can Manage, Can
 * Edit, Can Run, Can View — the way Databricks does for an app, a job, or a
 * Genie space. A level expands to the privileges this securable actually
 * accepts, and a higher level includes what the lower ones allow.
 */
import type { Privilege, SecurableType } from './governanceTypes';

const LEVEL_TYPES = new Set<SecurableType>([
  'agent',
  'job',
  'notebook',
  'dashboard',
  'query',
  'tool',
  'model',
  'secret',
  'page',
  'compute',
  'connection',
]);

export function usesPermissionLevels(type: SecurableType): boolean {
  return LEVEL_TYPES.has(type);
}

export interface PermissionLevel {
  id: string;
  label: string;
  privileges: Privilege[];
}

export function permissionLevelsFor(applicable: readonly Privilege[]): PermissionLevel[] {
  const has = (privilege: Privilege) => applicable.includes(privilege);
  const levels: PermissionLevel[] = [];

  if (has('MANAGE')) {
    levels.push({ id: 'manage', label: 'Can Manage', privileges: ['MANAGE'] });
  }

  const edit: Privilege[] = [];
  if (has('EDIT')) edit.push('EDIT');
  if (has('MODIFY')) edit.push('MODIFY');
  if (has('EXECUTE')) edit.push('EXECUTE');
  if (has('USE_COMPUTE')) edit.push('USE_COMPUTE');
  if (has('SELECT')) edit.push('SELECT');
  if (has('BROWSE')) edit.push('BROWSE');
  if (edit.includes('EDIT') || edit.includes('MODIFY')) {
    levels.push({ id: 'edit', label: 'Can Edit', privileges: edit });
  }

  const run: Privilege[] = [];
  if (has('EXECUTE')) run.push('EXECUTE');
  if (has('USE_COMPUTE')) run.push('USE_COMPUTE');
  if (has('SELECT') && (has('EXECUTE') || has('USE_COMPUTE'))) run.push('SELECT');
  if (has('BROWSE') && run.length > 0) run.push('BROWSE');
  if (run.includes('EXECUTE') || run.includes('USE_COMPUTE')) {
    levels.push({
      id: 'run',
      label: has('EXECUTE') ? 'Can Run' : 'Can Use',
      privileges: run,
    });
  }

  if (has('BROWSE') || has('SELECT')) {
    levels.push({
      id: 'view',
      label: 'Can View',
      privileges: has('BROWSE') ? ['BROWSE'] : ['SELECT'],
    });
  }

  return levels;
}

/** The level a direct grant set represents. MANAGE wins, then edit, then run. */
export function levelForPrivileges(
  levels: readonly PermissionLevel[],
  held: readonly string[],
): PermissionLevel | null {
  if (levels.length === 0) return null;
  const set = new Set(held);
  if (set.has('MANAGE')) return levels.find((level) => level.id === 'manage') ?? levels[0];
  if (set.has('EDIT') || set.has('MODIFY')) return levels.find((level) => level.id === 'edit') ?? levels[0];
  if (set.has('EXECUTE') || set.has('USE_COMPUTE')) return levels.find((level) => level.id === 'run') ?? levels[0];
  return levels.find((level) => level.id === 'view') ?? levels[levels.length - 1];
}
