import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Code2, Columns2, Eye, FilePlus, FileText, Folder, FolderPlus, Loader2, Trash2, X } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { SecondarySplitLayout } from "@/components/layout/SecondarySplitLayout";
import { agentRuntimeApi, type AgentCatalogItem } from "@/modules/agents/agentRuntimeApi";
import { useAgents } from "@/modules/agents/hooks/useAgents";
import {
  useCreateSkill,
  useSkill,
  useUpdateSkill,
  type Skill,
  type SkillFile,
} from "@/modules/agents/hooks/useSkills";
import { useToast } from "@/lib/toast";

const STARTER = `---
name: my-skill
description: When to use this skill.
---

# My skill
`;

type MarkdownView = "code" | "preview" | "split";

const MARKDOWN_VIEWS: { id: MarkdownView; label: string; icon: typeof Code2 }[] = [
  { id: "code", label: "Code", icon: Code2 },
  { id: "preview", label: "Preview", icon: Eye },
  { id: "split", label: "Side by side", icon: Columns2 },
];

function isMarkdownPath(path: string | undefined): boolean {
  return !!path && path.toLowerCase().endsWith(".md");
}

function markdownBody(content: string): string {
  const frontmatter = content.match(/^---\r?\n[\s\S]*?\r?\n---\r?\n*/);
  return (frontmatter ? content.slice(frontmatter[0].length) : content).trim();
}

type TreeNode = {
  name: string;
  path: string;
  kind: "file" | "dir";
  children: TreeNode[];
};

function buildTree(files: SkillFile[]): TreeNode[] {
  const root: TreeNode[] = [];
  for (const file of [...files].sort((a, b) => a.path.localeCompare(b.path))) {
    const parts = file.path.split("/");
    let level = root;
    let acc = "";
    parts.forEach((part, index) => {
      acc = acc ? `${acc}/${part}` : part;
      const kind: TreeNode["kind"] = index === parts.length - 1 ? "file" : "dir";
      let node = level.find((item) => item.name === part && item.kind === kind);
      if (!node) {
        node = { name: part, path: acc, kind, children: [] };
        level.push(node);
      }
      level = node.children;
    });
  }
  return root;
}

function cleanPath(value: string): string {
  return value.trim().replace(/\\/g, "/").replace(/^\/+/, "").replace(/\/+$/, "");
}

function pathAllowed(path: string): boolean {
  if (!path || path.includes("\0") || path.includes(":")) return false;
  return path.split("/").every((part) => part && part !== "." && part !== ".." && !part.startsWith("."));
}

function readFrontmatter(text: string): { name: string; description: string } {
  const match = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!match) return { name: "skill", description: "Skill" };
  const name = (match[1].match(/^name:\s*(.+)$/m)?.[1] || "skill").trim().replace(/^['"]|['"]$/g, "");
  const description = (match[1].match(/^description:\s*(.+)$/m)?.[1] || "Skill").trim().replace(/^['"]|['"]$/g, "");
  return { name: name || "skill", description: description || "Skill" };
}

function errorText(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => (item && typeof item === "object" && "msg" in item ? String(item.msg) : String(item))).join(" ");
  }
  return "Failed to save skill";
}

export function SkillPackageEditor({
  skillId,
  leading,
  onSaved,
}: {
  skillId: number | null;
  leading?: ReactNode;
  onSaved: (skill: Skill) => void;
}) {
  const toast = useToast();
  const detail = useSkill(skillId);
  const agents = useAgents();
  const runtime = useQuery({
    queryKey: ["agent-runtime", "agents"],
    queryFn: () => agentRuntimeApi.listAgents(),
    staleTime: 60_000,
  });
  const createMutation = useCreateSkill();
  const updateMutation = useUpdateSkill();

  const [files, setFiles] = useState<SkillFile[]>([{ path: "SKILL.md", content: STARTER }]);
  const [openTabs, setOpenTabs] = useState<string[]>(["SKILL.md"]);
  const [selected, setSelected] = useState("SKILL.md");
  const [markdownView, setMarkdownView] = useState<MarkdownView>("code");
  const [draftPath, setDraftPath] = useState("references/notes.md");
  const [composer, setComposer] = useState<"file" | "folder" | null>(null);
  const [triggerHints, setTriggerHints] = useState("");
  const [agentIds, setAgentIds] = useState<number[]>([]);
  const [runtimeAgents, setRuntimeAgents] = useState<string[]>([]);
  const [renamePath, setRenamePath] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const loadedKey = useRef("");

  useEffect(() => {
    const skill = detail.data;
    if (!skill) return;
    const key = `${skill.id}:${skill.updated_at}`;
    if (loadedKey.current === key) return;
    loadedKey.current = key;
    const next = skill.files?.length ? skill.files : [{ path: "SKILL.md", content: skill.body || "" }];
    setFiles(next);
    setOpenTabs(["SKILL.md"]);
    setSelected("SKILL.md");
    setTriggerHints((skill.trigger_hints || []).join(", "));
    setAgentIds(skill.agent_ids || []);
    setRuntimeAgents(skill.runtime_agents || []);
  }, [detail.data]);

  const tree = useMemo(() => buildTree(files), [files]);
  const current = files.find((file) => file.path === selected) ?? files[0];
  const saving = createMutation.isPending || updateMutation.isPending;
  const workspaceAgents = (agents.data || []).filter((agent) => agent.is_active);
  const runtimeChoices: AgentCatalogItem[] = runtime.data || [];

  const openFile = (path: string) => {
    setOpenTabs((prev) => (prev.includes(path) ? prev : [...prev, path]));
    setSelected(path);
  };

  const closeTab = (path: string) => {
    const remaining = openTabs.filter((item) => item !== path);
    const tabs = remaining.length ? remaining : ["SKILL.md"];
    setOpenTabs(tabs);
    if (selected === path) {
      const index = Math.max(0, openTabs.indexOf(path) - 1);
      setSelected(tabs[Math.min(index, tabs.length - 1)]);
    }
  };

  const updateContent = (content: string) => {
    if (!current) return;
    setFiles((prev) => prev.map((file) => (file.path === current.path ? { ...file, content } : file)));
  };

  const addPath = (path: string, content = "") => {
    const clean = cleanPath(path);
    if (!pathAllowed(clean)) {
      toast.error("Use a relative path such as references/notes.md");
      return;
    }
    if (files.some((file) => file.path === clean)) {
      openFile(clean);
      return;
    }
    setFiles((prev) => [...prev, { path: clean, content }]);
    openFile(clean);
  };

  const removePath = (path: string) => {
    if (path === "SKILL.md") {
      toast.error("SKILL.md stays in the package");
      return;
    }
    const prefix = path.endsWith("/") ? path : `${path}/`;
    const next = files.filter((file) => file.path !== path && !file.path.startsWith(prefix));
    if (!next.some((file) => file.path === "SKILL.md")) {
      toast.error("SKILL.md stays in the package");
      return;
    }
    setFiles(next);
    setOpenTabs((prev) => {
      const kept = prev.filter((item) => next.some((file) => file.path === item));
      return kept.length ? kept : ["SKILL.md"];
    });
    if (!next.some((file) => file.path === selected)) setSelected("SKILL.md");
  };

  const commitRename = () => {
    if (!renamePath) return;
    const clean = cleanPath(renameValue);
    if (!pathAllowed(clean)) {
      toast.error("Use a relative path such as references/notes.md");
      return;
    }
    const source = files.find((file) => file.path === renamePath);
    const isDir = !source;
    if (renamePath === "SKILL.md" || (!isDir && clean !== "SKILL.md" && renamePath === "SKILL.md")) {
      toast.error("SKILL.md stays at the root of the skill");
      return;
    }
    if (files.some((file) => file.path === clean && file.path !== renamePath)) {
      toast.error("That path already exists");
      return;
    }
    const next = files.map((file) => {
      if (file.path === renamePath) return { ...file, path: clean };
      if (isDir && (file.path === renamePath || file.path.startsWith(`${renamePath}/`))) {
        return { ...file, path: `${clean}${file.path.slice(renamePath.length)}` };
      }
      return file;
    });
    if (next.filter((file) => file.path === "SKILL.md").length !== 1) {
      toast.error("SKILL.md stays at the root of the skill");
      return;
    }
    setFiles(next);
    setOpenTabs((prev) => prev.map((item) => {
      if (item === renamePath) return clean;
      if (isDir && (item === renamePath || item.startsWith(`${renamePath}/`))) {
        return `${clean}${item.slice(renamePath.length)}`;
      }
      return item;
    }));
    setSelected((current) => {
      if (current === renamePath) return clean;
      if (isDir && (current === renamePath || current.startsWith(`${renamePath}/`))) {
        return `${clean}${current.slice(renamePath.length)}`;
      }
      return current;
    });
    setRenamePath(null);
  };

  const save = async () => {
    const skillMd = files.find((file) => file.path === "SKILL.md")?.content ?? "";
    const meta = readFrontmatter(skillMd);
    const hints = triggerHints.split(",").map((hint) => hint.trim()).filter(Boolean);
    const payload = {
      name: meta.name,
      description: meta.description,
      body: skillMd,
      trigger_hints: hints,
      files,
      agent_ids: agentIds,
      runtime_agents: runtimeAgents,
    };
    try {
      const saved = skillId == null
        ? await createMutation.mutateAsync(payload)
        : await updateMutation.mutateAsync({ skillId, payload });
      toast.success(skillId == null ? "Skill created" : "Skill updated");
      onSaved(saved);
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const toggleAgent = (id: number) => {
    setAgentIds((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]));
  };

  const toggleRuntime = (id: string) => {
    setRuntimeAgents((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]));
  };

  const confirmComposer = () => {
    if (composer === "folder") {
      addPath(`${cleanPath(draftPath).replace(/\.md$/i, "") || "references"}/notes.md`, "");
    } else {
      addPath(draftPath);
    }
    setComposer(null);
  };

  const renderNode = (node: TreeNode, depth: number) => {
    const renaming = renamePath === node.path;
    const active = node.kind === "file" && node.path === current?.path;
    return (
      <div key={`${node.kind}:${node.path}`}>
        <div className={`skill-file-row${node.kind === "dir" ? " is-dir" : ""}${active ? " is-active" : ""}`} style={{ paddingLeft: 6 + depth * 14 }}>
          {node.kind === "dir" ? <Folder size={14} /> : <FileText size={14} />}
          {renaming ? (
            <input
              className="form-control"
              value={renameValue}
              autoFocus
              aria-label={`Rename ${node.path}`}
              onChange={(event) => setRenameValue(event.target.value)}
              onBlur={commitRename}
              onKeyDown={(event) => {
                if (event.key === "Enter") commitRename();
                if (event.key === "Escape") setRenamePath(null);
              }}
              style={{ height: 24, fontSize: 12, flex: 1 }}
            />
          ) : (
            <button
              type="button"
              onClick={() => node.kind === "file" && openFile(node.path)}
              onDoubleClick={() => {
                if (node.path === "SKILL.md") return;
                setRenamePath(node.path);
                setRenameValue(node.path);
              }}
              style={{ flex: 1, textAlign: "left", border: "none", background: "transparent", padding: 0, font: "inherit", color: "inherit", cursor: "inherit" }}
            >
              <span>{node.name}</span>
            </button>
          )}
          {node.path !== "SKILL.md" && !renaming && (
            <button type="button" className="btn-icon skill-file-remove" title="Remove" onClick={() => removePath(node.path)}>
              <Trash2 size={12} />
            </button>
          )}
        </div>
        {node.children.map((child) => renderNode(child, depth + 1))}
      </div>
    );
  };

  const visibleTabs = openTabs.filter((path) => files.some((file) => file.path === path));
  const tabs = visibleTabs.length ? visibleTabs : ["SKILL.md"];
  const markdownOpen = isMarkdownPath(current?.path);
  const showCode = !markdownOpen || markdownView !== "preview";
  const showPreview = markdownOpen && markdownView !== "code";
  const previewText = markdownBody(current?.content ?? "");

  return (
    <div className="skill-builder">
      <div className="skill-builder-toolbar">
        {leading}
        <button type="button" className="btn btn-primary btn-sm" onClick={save} disabled={saving || (skillId != null && detail.isLoading)}>
          {saving ? <Loader2 size={12} className="spin" /> : "Save"}
        </button>
      </div>
      {skillId != null && detail.isLoading ? (
        <div className="table-empty"><Loader2 size={18} className="spin" /> Loading skill...</div>
      ) : (
        <SecondarySplitLayout
          storageKey="skill-builder-files"
          defaultSidebarWidth={260}
          minSidebarWidth={160}
          maxSidebarWidth={420}
          sidebar={
            <div className="skill-builder-sidebar">
              <div className="skill-builder-sidebar-header">
                <h2>Files</h2>
                <div className="skill-builder-sidebar-actions">
                  <button type="button" className="btn-icon" title="Add file" onClick={() => setComposer("file")}>
                    <FilePlus size={14} />
                  </button>
                  <button type="button" className="btn-icon" title="Add folder" onClick={() => setComposer("folder")}>
                    <FolderPlus size={14} />
                  </button>
                </div>
              </div>
              {composer && (
                <div className="skill-builder-composer">
                  <input
                    className="form-control"
                    value={draftPath}
                    autoFocus
                    onChange={(event) => setDraftPath(event.target.value)}
                    aria-label={composer === "folder" ? "New folder path" : "New file path"}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") confirmComposer();
                      if (event.key === "Escape") setComposer(null);
                    }}
                  />
                  <button type="button" className="btn btn-secondary btn-sm" onClick={confirmComposer}>Add</button>
                </div>
              )}
              <div className="skill-builder-tree">
                {tree.map((node) => renderNode(node, 0))}
              </div>
            </div>
          }
        >
          <div className="skill-builder-main">
            <div className="skill-builder-tabs" role="tablist" aria-label="Open files">
              {tabs.map((path) => {
                const active = path === current?.path;
                return (
                  <div key={path} className={`skill-builder-tab${active ? " is-active" : ""}`} title={path}>
                    <FileText size={13} />
                    <button type="button" role="tab" aria-selected={active} onClick={() => setSelected(path)} style={{ border: "none", background: "transparent", padding: 0, font: "inherit", color: "inherit", cursor: "pointer", minWidth: 0 }}>
                      <span>{path.split("/").pop()}</span>
                    </button>
                    <button type="button" className="skill-builder-tab-close" title={`Close ${path}`} aria-label={`Close ${path}`} onClick={() => closeTab(path)}>
                      <X size={12} />
                    </button>
                  </div>
                );
              })}
            </div>
            <div className="skill-builder-stage">
              {markdownOpen && (
                <div className="skill-md-view" role="radiogroup" aria-label="Markdown view">
                  {MARKDOWN_VIEWS.map((view) => {
                    const Icon = view.icon;
                    return (
                      <button
                        key={view.id}
                        type="button"
                        role="radio"
                        aria-checked={markdownView === view.id}
                        aria-label={view.label}
                        title={view.label}
                        className={markdownView === view.id ? "is-active" : ""}
                        onClick={() => setMarkdownView(view.id)}
                      >
                        <Icon size={14} />
                      </button>
                    );
                  })}
                </div>
              )}
              <div className={`skill-builder-stage-body${showCode && showPreview ? " is-split" : ""}`}>
              {showCode && (
                <textarea
                  className="skill-builder-editor"
                  aria-label={current?.path || "Skill file"}
                  value={current?.content ?? ""}
                  onChange={(event) => updateContent(event.target.value)}
                  spellCheck={false}
                />
              )}
              {showPreview && (
                <div className="skill-md-preview" aria-label="Markdown preview">
                  {previewText ? (
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{previewText}</ReactMarkdown>
                  ) : (
                    <p className="skill-md-empty">Nothing to preview yet.</p>
                  )}
                </div>
              )}
              </div>
            </div>
            <details className="skill-builder-assignment">
              <summary>
                <ChevronRight size={14} className="skill-builder-chevron" />
                Assignment
              </summary>
              <div className="skill-builder-assignment-body">
            <label className="form-label" style={{ marginBottom: 0 }}>
              Trigger hints
              <input
                className="form-control"
                value={triggerHints}
                onChange={(event) => setTriggerHints(event.target.value)}
                placeholder="work order, repair log"
                style={{ marginTop: 4 }}
              />
            </label>
                <fieldset>
                  <legend>Workspace agents</legend>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 120, overflowY: "auto" }}>
                {workspaceAgents.length === 0 && (
                  <span style={{ fontSize: "0.75rem", color: "var(--color-text-muted)" }}>No workspace agents yet.</span>
                )}
                {workspaceAgents.map((agent) => (
                  <label key={agent.id} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: "0.8rem" }}>
                    <input type="checkbox" checked={agentIds.includes(agent.id)} onChange={() => toggleAgent(agent.id)} />
                    {agent.name}
                  </label>
                ))}
              </div>
            </fieldset>
                <fieldset>
                  <legend>Agent runtime</legend>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 120, overflowY: "auto" }}>
                {runtimeChoices.map((agent) => (
                  <label key={agent.id} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: "0.8rem" }}>
                    <input type="checkbox" checked={runtimeAgents.includes(agent.id)} onChange={() => toggleRuntime(agent.id)} />
                    {agent.label}
                  </label>
                ))}
              </div>
            </fieldset>
          </div>
            </details>
          </div>
        </SecondarySplitLayout>
      )}
    </div>
  );
}
