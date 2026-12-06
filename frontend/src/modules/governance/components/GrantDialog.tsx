/**
 * Grant privileges on a Unity Catalog-style securable.
 *
 * Matches the Databricks Catalog Explorer grant dialog: pick one or more
 * principals, optionally start from a privilege preset, then tick the
 * privileges that apply to this object. Privileges the securable does not
 * accept are omitted. ALL PRIVILEGES expands to every applicable privilege
 * except MANAGE, which stays its own checkbox.
 */
import { useEffect, useMemo, useState } from 'react';
import { X } from 'lucide-react';

import { useToast } from '@/lib/toast';

import {
  useApplicablePrivileges,
  useCreateGrant,
  usePrincipalOptions,
  usePrivilegeVocabulary,
} from '../hooks/useGovernance';
import type { PrincipalOption, Privilege, SecurableRef } from '../governanceTypes';

interface Props {
  securable: SecurableRef;
  /** Shown in the title when the API name is an id. */
  objectLabel?: string;
  onClose: () => void;
}

interface PrivilegeGroup {
  title: string;
  privileges: Privilege[];
}

const GROUPED: PrivilegeGroup[] = [
  { title: 'Prerequisite', privileges: ['USE'] },
  { title: 'Metadata', privileges: ['BROWSE'] },
  { title: 'Read', privileges: ['EXECUTE', 'SELECT', 'USE_COMPUTE'] },
  { title: 'Edit', privileges: ['MODIFY', 'EDIT'] },
  { title: 'Create', privileges: ['CREATE'] },
];

export default function GrantDialog({ securable, objectLabel, onClose }: Props) {
  const toast = useToast();
  const vocabulary = usePrivilegeVocabulary();
  const applicable = useApplicablePrivileges(securable.securable_type);
  const principals = usePrincipalOptions();
  const createGrant = useCreateGrant(securable);

  const applicableSet = useMemo(() => new Set(applicable), [applicable]);
  const groups = useMemo(
    () => GROUPED
      .map((group) => ({
        title: group.title,
        privileges: group.privileges.filter((privilege) => applicableSet.has(privilege)),
      }))
      .filter((group) => group.privileges.length > 0),
    [applicableSet],
  );

  const presets = useMemo(() => {
    const bundles = vocabulary.data?.bundles ?? {};
    const narrow = (name: string) => (bundles[name] ?? []).filter((privilege) => applicableSet.has(privilege) && privilege !== 'MANAGE');
    return [
      { id: 'reader', label: 'Data Reader', privileges: narrow('viewer') },
      { id: 'editor', label: 'Data Editor', privileges: narrow('creator').length > 0 ? narrow('creator') : narrow('contributor') },
    ].filter((preset) => preset.privileges.length > 0);
  }, [vocabulary.data, applicableSet]);

  const [chosen, setChosen] = useState<PrincipalOption[]>([]);
  const [selected, setSelected] = useState<Set<Privilege>>(new Set());
  const [search, setSearch] = useState('');
  const [pickerOpen, setPickerOpen] = useState(false);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const allPrivileges = useMemo(
    () => applicable.filter((privilege) => privilege !== 'MANAGE'),
    [applicable],
  );
  const allChecked = allPrivileges.length > 0 && allPrivileges.every((privilege) => selected.has(privilege));
  const presetId = useMemo(() => {
    if (selected.has('MANAGE')) return 'custom';
    const current = Array.from(selected).sort().join(',');
    const match = presets.find((preset) => [...preset.privileges].sort().join(',') === current);
    return match?.id ?? 'custom';
  }, [presets, selected]);

  const matches = useMemo(() => {
    const taken = new Set(chosen.map((option) => option.id));
    const term = search.trim().toLowerCase();
    return principals.options.filter((option) => {
      if (taken.has(option.id)) return false;
      if (!term) return true;
      return option.label.toLowerCase().includes(term)
        || option.detail?.toLowerCase().includes(term)
        || option.id.toLowerCase().includes(term);
    });
  }, [principals.options, chosen, search]);

  const toggle = (privilege: Privilege) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(privilege)) next.delete(privilege);
      else next.add(privilege);
      return next;
    });
  };

  const applyPreset = (id: string) => {
    if (id === 'custom') return;
    const preset = presets.find((item) => item.id === id);
    if (!preset) return;
    setSelected(new Set(preset.privileges));
  };

  const toggleAll = () => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (allChecked) {
        for (const privilege of allPrivileges) next.delete(privilege);
      } else {
        for (const privilege of allPrivileges) next.add(privilege);
      }
      return next;
    });
  };

  const canSubmit = chosen.length > 0 && selected.size > 0 && !createGrant.isPending;

  const handleSubmit = async () => {
    if (!canSubmit) return;
    const privileges = Array.from(selected);
    try {
      await Promise.all(chosen.map((principal) => createGrant.mutateAsync({
        ...securable,
        principal_id: principal.id,
        principal_type: principal.type,
        privileges,
      })));
      const who = chosen.length === 1 ? chosen[0].label : `${chosen.length} principals`;
      toast.success(`Granted ${privileges.length} privilege${privileges.length === 1 ? '' : 's'} to ${who}.`);
      onClose();
    } catch (error) {
      toast.error(errorMessage(error, 'Could not grant access.'));
    }
  };

  const titleName = objectLabel || securable.name;
  const inheritance = inheritanceNote(securable.securable_type);

  return (
    <div className="uc-modal-overlay" onClick={onClose}>
      <div
        className="uc-modal gov-grant-modal"
        onClick={(event) => event.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="gov-grant-title"
      >
        <div className="uc-modal-header">
          <h3 id="gov-grant-title">Grant on {titleName}</h3>
          <button type="button" className="uc-icon-btn" aria-label="Close" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="uc-modal-body">
          {inheritance && <p className="gov-grant-note">{inheritance}</p>}

          <div className="uc-field">
            <label className="uc-field-label" htmlFor="gov-grant-principals">Principals*</label>
            <div className="gov-multi-principal">
              {chosen.map((option) => (
                <span className="gov-principal-chip" key={option.id}>
                  {option.label}
                  <button
                    type="button"
                    aria-label={`Remove ${option.label}`}
                    onClick={() => setChosen((prev) => prev.filter((item) => item.id !== option.id))}
                  >
                    <X size={12} />
                  </button>
                </span>
              ))}
              <input
                id="gov-grant-principals"
                value={search}
                placeholder={chosen.length === 0 ? 'Type to add multiple principals' : ''}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPickerOpen(true);
                }}
                onFocus={() => setPickerOpen(true)}
              />
              {pickerOpen && (
                <div className="gov-multi-menu" role="listbox">
                  {principals.isLoading && <div className="uc-empty-inline">Loading principals…</div>}
                  {!principals.isLoading && matches.length === 0 && (
                    <div className="uc-empty-inline">No matching principals.</div>
                  )}
                  {matches.slice(0, 8).map((option) => (
                    <button
                      key={option.id}
                      type="button"
                      role="option"
                      onClick={() => {
                        setChosen((prev) => [...prev, option]);
                        setSearch('');
                        setPickerOpen(false);
                      }}
                    >
                      <span>{option.label}</span>
                      {option.detail && <span className="gov-principal-detail">{option.detail}</span>}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="uc-field">
            <label className="uc-field-label" htmlFor="gov-grant-preset">Privilege preset</label>
            <select
              id="gov-grant-preset"
              className="gov-privilege-select"
              value={presetId}
              onChange={(event) => applyPreset(event.target.value)}
            >
              <option value="custom">Custom</option>
              {presets.map((preset) => (
                <option key={preset.id} value={preset.id}>{preset.label}</option>
              ))}
            </select>
          </div>

          {vocabulary.isError && (
            <div className="uc-empty-inline">Could not load the privilege list.</div>
          )}

          <div className="gov-priv-grid">
            {groups.map((group) => (
              <div className="gov-priv-group" key={group.title}>
                <h4>{group.title}</h4>
                {group.privileges.map((privilege) => (
                  <label className="gov-priv-check" key={privilege}>
                    <input
                      type="checkbox"
                      checked={selected.has(privilege)}
                      onChange={() => toggle(privilege)}
                    />
                    <span>{privilege === 'USE_COMPUTE' ? 'USE COMPUTE' : privilege}</span>
                  </label>
                ))}
              </div>
            ))}
          </div>

          <div className="gov-priv-footer">
            {allPrivileges.length > 0 && (
              <label className="gov-priv-check">
                <input type="checkbox" checked={allChecked} onChange={toggleAll} />
                <span>
                  ALL PRIVILEGES
                  <span className="gov-priv-hint">gives all privileges</span>
                </span>
              </label>
            )}
            {applicableSet.has('MANAGE') && (
              <label className="gov-priv-check">
                <input
                  type="checkbox"
                  checked={selected.has('MANAGE')}
                  onChange={() => toggle('MANAGE')}
                />
                <span>
                  MANAGE
                  <span className="gov-priv-hint">
                    gives ownership-like ability for the object, such as managing permissions, dropping, or renaming
                  </span>
                </span>
              </label>
            )}
          </div>
        </div>

        <div className="uc-modal-footer">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleSubmit}
            disabled={!canSubmit}
          >
            {createGrant.isPending ? 'Granting…' : 'Confirm'}
          </button>
        </div>
      </div>
    </div>
  );
}

function inheritanceNote(type: SecurableRef['securable_type']): string | null {
  if (type === 'catalog') {
    return 'Granted privileges will be inherited by applicable objects (e.g. schemas, tables) in this catalog.';
  }
  if (type === 'schema') {
    return 'Granted privileges will be inherited by applicable objects (e.g. tables) in this schema.';
  }
  return null;
}

function errorMessage(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
}
