/**
 * Permission Settings, in the Databricks workspace-object style.
 *
 * One row per principal, a permission dropdown (Can Manage, Can Edit, Can Run,
 * Can View), and an add row. Workspace admins are shown as an inherited Can
 * Manage row and cannot be removed. Nothing is written until Save.
 */
import { useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Bot, Loader2, User as UserIcon, Users } from 'lucide-react';

import { useToast } from '@/lib/toast';

import { createGrant, revokeGrant } from '../governanceApi';
import {
  governanceKeys,
  useApplicablePrivileges,
  useGrants,
  useOwner,
  usePrincipalOptions,
  usePrivilegeVocabulary,
} from '../hooks/useGovernance';
import {
  levelForPrivileges,
  permissionLevelsFor,
  type PermissionLevel,
} from '../permissionLevels';
import type { Grant, PrincipalOption, PrincipalType, SecurableRef } from '../governanceTypes';

interface Props {
  securable: SecurableRef;
  objectLabel: string;
  canManage: boolean;
  isLoadingAccess: boolean;
  /** Closes the surrounding dialog after Save, and whenever Cancel is clicked. */
  onClose?: () => void;
}

interface DraftRow {
  principalId: string;
  principalType: PrincipalType;
  levelId: string;
  /** Privileges currently stored, so a level change can revoke the old set. */
  stored: string[];
}

export default function PermissionSettings({
  securable,
  objectLabel,
  canManage,
  isLoadingAccess,
  onClose,
}: Props) {
  const toast = useToast();
  const qc = useQueryClient();
  const principals = usePrincipalOptions();
  const ownerQuery = useOwner(securable);
  const grants = useGrants(securable, canManage);
  const vocabulary = usePrivilegeVocabulary();
  const applicable = useApplicablePrivileges(securable.securable_type);

  const levels = useMemo(() => permissionLevelsFor(applicable), [applicable]);
  const saved = useMemo(
    () => rowsFromGrants(grants.data ?? [], securable, levels),
    [grants.data, securable, levels],
  );

  const [draft, setDraft] = useState<DraftRow[] | null>(null);
  const [addId, setAddId] = useState('');
  const [addLevelId, setAddLevelId] = useState('');
  const [saving, setSaving] = useState(false);

  const rows = draft ?? saved;
  const dirty = draft != null && signature(draft) !== signature(saved);
  const levelId = addLevelId || levels[0]?.id || '';

  const byId = useMemo(
    () => new Map(principals.options.map((option) => [option.id, option])),
    [principals.options],
  );
  const orderedRows = [...rows].sort((a, b) => {
    const left = byId.get(a.principalId)?.label ?? a.principalId;
    const right = byId.get(b.principalId)?.label ?? b.principalId;
    return left.localeCompare(right);
  });

  const owner = ownerQuery.data;
  const ownerOption = owner ? byId.get(owner.owner_principal_id) : undefined;
  const ownerListed = owner ? rows.some((row) => row.principalId === owner.owner_principal_id) : false;

  const taken = new Set(rows.map((row) => row.principalId));
  if (owner) taken.add(owner.owner_principal_id);
  const available = principals.options.filter((option) => !taken.has(option.id));

  const setRows = (next: DraftRow[]) => setDraft(next);

  const addPrincipal = () => {
    const option = available.find((item) => item.id === addId);
    const level = levels.find((item) => item.id === levelId);
    if (!option || !level) return;
    setRows([
      ...rows,
      { principalId: option.id, principalType: option.type, levelId: level.id, stored: [] },
    ]);
    setAddId('');
  };

  const cancel = () => {
    setDraft(null);
    setAddId('');
    onClose?.();
  };

  const save = async () => {
    if (!dirty) return;
    setSaving(true);
    try {
      const changes = diffRows(saved, rows, levels);
      for (const change of changes) {
        if (change.revoke.length > 0) {
          await revokeGrant({
            ...securable,
            principal_id: change.principalId,
            privileges: change.revoke,
          });
        }
        if (change.grant.length > 0) {
          await createGrant({
            ...securable,
            principal_id: change.principalId,
            principal_type: change.principalType,
            privileges: change.grant,
          });
        }
      }
      await qc.invalidateQueries({ queryKey: governanceKeys.grants(securable) });
      await qc.invalidateQueries({
        queryKey: ['governance', 'effective', securable.securable_type, securable.name],
      });
      setDraft(null);
      toast.success(`Permissions saved for ${objectLabel}.`);
      onClose?.();
    } catch (error) {
      toast.error(errorMessage(error, 'Could not save permissions.'));
    } finally {
      setSaving(false);
    }
  };

  if (isLoadingAccess || vocabulary.isLoading || (canManage && grants.isLoading)) {
    return (
      <div className="gov-permission-loading" role="status" aria-live="polite">
        <Loader2 size={22} className="spin" />
        <span>Loading permissions…</span>
      </div>
    );
  }

  if (levels.length === 0) {
    return <p className="gov-quiet">Could not load permissions.</p>;
  }

  return (
    <div className="dbx-perm">
      <table className="dbx-perm-table">
        <colgroup>
          <col />
          <col className="dbx-perm-col-level" />
          <col className="dbx-perm-col-action" />
        </colgroup>
        <thead>
          <tr>
            <th>Name</th>
            <th>Permission</th>
            <th />
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><PrincipalName label="Admins" type="group" /></td>
            <td className="dbx-perm-text">Can Manage</td>
            <td className="dbx-perm-aside">inherited</td>
          </tr>

          {owner && !ownerListed && (
            <tr>
              <td>
                <PrincipalName
                  label={ownerOption?.label ?? owner.owner_principal_id}
                  detail={ownerOption?.detail}
                  type={owner.owner_principal_type === 'group' ? 'group' : 'user'}
                />
              </td>
              <td>
                <select className="dbx-perm-select" aria-label="Owner permission" value="manage" disabled>
                  <option value="manage">Can Manage</option>
                </select>
              </td>
              <td />
            </tr>
          )}

          {orderedRows.map((row) => {
            const option = byId.get(row.principalId);
            const who = option?.label ?? row.principalId;
            return (
              <tr key={row.principalId}>
                <td>
                  <PrincipalName label={who} detail={option?.detail} type={row.principalType} />
                </td>
                <td>
                  <select
                    className="dbx-perm-select"
                    aria-label={`Permission for ${who}`}
                    value={row.levelId}
                    disabled={!canManage || saving}
                    onChange={(event) => {
                      setRows(rows.map((item) => (
                        item.principalId === row.principalId
                          ? { ...item, levelId: event.target.value }
                          : item
                      )));
                    }}
                  >
                    {levels.map((level) => (
                      <option key={level.id} value={level.id}>{level.label}</option>
                    ))}
                  </select>
                </td>
                <td className="dbx-perm-aside">
                  {canManage && (
                    <button
                      type="button"
                      className="dbx-perm-x"
                      aria-label={`Remove ${who}`}
                      disabled={saving}
                      onClick={() => setRows(rows.filter((item) => item.principalId !== row.principalId))}
                    >
                      ×
                    </button>
                  )}
                </td>
              </tr>
            );
          })}

          {canManage && (
            <tr className="dbx-perm-add">
              <td>
                <select
                  className="dbx-perm-select"
                  aria-label="Select user, group or service principal"
                  value={addId}
                  disabled={saving || principals.isLoading}
                  onChange={(event) => setAddId(event.target.value)}
                >
                  <option value="">
                    {principals.isLoading ? 'Loading…' : 'Select user, group or service principal...'}
                  </option>
                  <PrincipalOptions options={available} type="user" label="Users" />
                  <PrincipalOptions options={available} type="group" label="Groups" />
                  <PrincipalOptions options={available} type="service" label="Service principals" />
                </select>
              </td>
              <td>
                <select
                  className="dbx-perm-select"
                  aria-label="Permission to add"
                  value={levelId}
                  disabled={saving}
                  onChange={(event) => setAddLevelId(event.target.value)}
                >
                  {levels.map((level) => (
                    <option key={level.id} value={level.id}>{level.label}</option>
                  ))}
                </select>
              </td>
              <td className="dbx-perm-aside">
                <button
                  type="button"
                  className="dbx-perm-btn"
                  disabled={!addId || saving}
                  onClick={addPrincipal}
                >
                  Add
                </button>
              </td>
            </tr>
          )}
        </tbody>
      </table>

      {canManage && grants.isError && (
        <p className="gov-quiet dbx-perm-note">Could not load permissions.</p>
      )}

      {!canManage && !isLoadingAccess && (
        <p className="gov-quiet dbx-perm-note">
          Managing access requires the Can Manage permission. Ask its owner to grant it.
        </p>
      )}

      {canManage && (
        <div className="dbx-perm-footer">
          <button type="button" className="dbx-perm-btn" onClick={cancel} disabled={saving}>
            Cancel
          </button>
          <button type="button" className="dbx-perm-btn dbx-perm-btn-save" onClick={save} disabled={saving || !dirty}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      )}
    </div>
  );
}

function PrincipalName({
  label,
  detail,
  type,
}: {
  label: string;
  detail?: string;
  type: string;
}) {
  const Icon = type === 'group' ? Users : type === 'service' ? Bot : UserIcon;
  return (
    <span className="gov-permissions-who">
      <Icon size={15} aria-hidden="true" />
      <span>
        <span className="gov-principal-name">{label}</span>
        {emailLine(detail, label) && <span className="gov-principal-detail">{emailLine(detail, label)}</span>}
      </span>
    </span>
  );
}

function emailLine(detail?: string, label?: string): string | null {
  if (!detail || detail === label || !detail.includes('@')) return null;
  return `(${detail})`;
}

function PrincipalOptions({
  options,
  type,
  label,
}: {
  options: PrincipalOption[];
  type: PrincipalType;
  label: string;
}) {
  const group = options.filter((option) => option.type === type);
  if (group.length === 0) return null;
  return (
    <optgroup label={label}>
      {group.map((option) => (
        <option key={option.id} value={option.id}>
          {option.detail && option.detail !== option.label ? `${option.label} (${option.detail})` : option.label}
        </option>
      ))}
    </optgroup>
  );
}

function rowsFromGrants(
  grants: Grant[],
  securable: SecurableRef,
  levels: PermissionLevel[],
): DraftRow[] {
  const byPrincipal = new Map<string, { type: PrincipalType; privileges: string[] }>();
  for (const grant of grants) {
    if (!grant.privilege) continue;
    const onThisObject =
      grant.securable_name === securable.name
      || grant.securable_name === `${securable.securable_type}:${securable.name}`;
    if (!onThisObject) continue;
    const current = byPrincipal.get(grant.principal_id) ?? {
      type: (grant.principal_type as PrincipalType) || 'user',
      privileges: [],
    };
    current.privileges.push(grant.privilege);
    byPrincipal.set(grant.principal_id, current);
  }

  return Array.from(byPrincipal.entries())
    .map(([principalId, entry]) => {
      const level = levelForPrivileges(levels, entry.privileges);
      return {
        principalId,
        principalType: entry.type,
        levelId: level?.id ?? levels[0]?.id ?? 'view',
        stored: entry.privileges,
      };
    })
    .sort((a, b) => a.principalId.localeCompare(b.principalId));
}

function signature(rows: DraftRow[]): string {
  return rows
    .map((row) => `${row.principalId}:${row.levelId}`)
    .sort()
    .join('|');
}

function diffRows(
  saved: DraftRow[],
  draft: DraftRow[],
  levels: PermissionLevel[],
): { principalId: string; principalType: PrincipalType; grant: string[]; revoke: string[] }[] {
  const levelById = new Map(levels.map((level) => [level.id, level]));
  const savedById = new Map(saved.map((row) => [row.principalId, row]));
  const draftById = new Map(draft.map((row) => [row.principalId, row]));
  const changes: { principalId: string; principalType: PrincipalType; grant: string[]; revoke: string[] }[] = [];

  for (const [principalId, row] of savedById) {
    const next = draftById.get(principalId);
    if (!next) {
      changes.push({ principalId, principalType: row.principalType, grant: [], revoke: row.stored });
      continue;
    }
    if (next.levelId === row.levelId) continue;
    const nextPrivileges = levelById.get(next.levelId)?.privileges ?? [];
    const nextSet = new Set<string>(nextPrivileges);
    const storedSet = new Set(row.stored);
    changes.push({
      principalId,
      principalType: next.principalType,
      revoke: row.stored.filter((privilege) => !nextSet.has(privilege)),
      grant: nextPrivileges.filter((privilege) => !storedSet.has(privilege)),
    });
  }

  for (const [principalId, row] of draftById) {
    if (savedById.has(principalId)) continue;
    changes.push({
      principalId,
      principalType: row.principalType,
      grant: levelById.get(row.levelId)?.privileges ?? [],
      revoke: [],
    });
  }

  return changes.filter((change) => change.grant.length > 0 || change.revoke.length > 0);
}

function errorMessage(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
}
