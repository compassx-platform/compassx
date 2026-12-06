import React, { useState, useEffect, useRef } from "react";
import { useParams } from "react-router-dom";
import { useScopedNavigate } from "@/lib/appNavigation";
import {
  SlidersHorizontal,
  MessageSquare,
  Save,
  Loader2,
  BookOpen,
  Check,
  Plus,
  Info,
  Trash2,
  Edit2,
  FileText,
  Search,
  ChevronDown,
  ChevronRight,
  X,
  Wrench,
  ArrowLeft,
  ArrowRight,
  Bot,
  Server,
  Terminal,
  Globe,
  Database,
  Cpu,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useAgent, useCreateAgent, useUpdateAgent, type Agent } from "@/modules/agents/hooks/useAgents";
import { fetchAIGatewayModels } from "@/modules/ai_gateway/api";
import {
  useAgentContext,
  useCreateAgentContext,
  useUpdateAgentContext,
  useDeleteAgentContext,
  type AgentContextEntry,
} from "@/modules/agents/hooks/useAgentContext";
import { useSkills } from "@/modules/agents/hooks/useSkills";
import { AVAILABLE_TOOLS, getAvailableTool } from "@/modules/agents/toolCatalog";
import { AgentConfigPanel, type AgentManifestData } from "@/modules/agents/components/AgentConfigPanel";
import { fetchMCPServers } from "@/modules/ai_gateway/api";
import { type MCPServer } from "@/modules/ai_gateway/types";
import { PageTabs } from "@/components/common/PageTabs";
import { useToast } from "@/lib/toast";

export interface AgentCustomizationsViewProps {
  agentId?: number | null;
  onClose?: () => void;
  onSaveSuccess?: (agent: Agent) => void;
  isStandalonePage?: boolean;
  isDrawer?: boolean;
}

export const CUSTOMIZATION_TABS = [
  { value: "about", label: "About" },
  { value: "instruction", label: "Instruction" },
  { value: "tools", label: "Tools" },
  { value: "mcp", label: "MCP" },
  { value: "skills", label: "Skills" },
  { value: "context", label: "Context" },
] as const;

export type CustomizationTab = (typeof CUSTOMIZATION_TABS)[number]["value"];

export const AgentCustomizationsView: React.FC<AgentCustomizationsViewProps> = ({
  agentId: propAgentId,
  onClose,
  onSaveSuccess,
  isStandalonePage = false,
  isDrawer = false,
}) => {
  const { agentId: routeAgentIdStr } = useParams<{ agentId?: string }>();
  const parsedRouteId = routeAgentIdStr ? parseInt(routeAgentIdStr, 10) : NaN;
  const resolvedAgentId = propAgentId !== undefined ? propAgentId : (!isNaN(parsedRouteId) ? parsedRouteId : null);
  const isCreating = resolvedAgentId == null;

  const navigate = useScopedNavigate();
  const toast = useToast();
  const customizationTabs = CUSTOMIZATION_TABS;

  const { data: agent, isLoading: isLoadingAgent } = useAgent(resolvedAgentId);
  const createMutation = useCreateAgent();
  const updateMutation = useUpdateAgent();
  const [gatewayModels, setGatewayModels] = useState<{ id: string; label: string }[]>([]);
  useEffect(() => {
    let cancelled = false;
    fetchAIGatewayModels()
      .then((models) => {
        if (!cancelled) setGatewayModels((models || []).map((model) => ({ id: model.id, label: model.id })));
      })
      .catch(() => {
        if (!cancelled) setGatewayModels([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  const { data: allSkills = [] } = useSkills();
  const { data: remoteContextEntries = [] } = useAgentContext(resolvedAgentId);
  const createContextMutation = useCreateAgentContext();
  const updateContextMutation = useUpdateAgentContext();
  const deleteContextMutation = useDeleteAgentContext();

  const { data: allMcpServers = [] } = useQuery({
    queryKey: ["ai-gateway-mcp-servers"],
    queryFn: fetchMCPServers,
    staleTime: 30_000,
  });

  // Only external MCP servers (subprocess or remote_sse, non-builtin)
  const externalMcpServers = (allMcpServers || []).filter(
    (s) => !s.is_builtin && s.server_type !== "native"
  );

  const [activeTab, setActiveTab] = useState<CustomizationTab>("about");

  // Form State
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [prompt, setPrompt] = useState("");
  const [gatewayModel, setGatewayModel] = useState("");
  const [visibility, setVisibility] = useState<"shared" | "private">("shared");
  const [isOrchestrator, setIsOrchestrator] = useState(false);
  const [manifest, setManifest] = useState<AgentManifestData>({
    agent_id: "custom-agent",
    display_name: "Custom Agent",
    base_profile: "reactive_agent",
    capabilities: {
      planning: { enabled: false, router_thresholds: "default", max_retry_attempts: 3 },
      checkpoints: { enabled: false, gated_write_categories: [] },
      document_upload: { enabled: true, accepted_types: ["pdf", "docx", "xlsx", "csv", "txt", "md", "json", "png", "jpg", "jpeg", "webp", "gif", "svg"] },
      artifact_visibility: { enabled: true, link_resolution: true, diff_capture: true },
    },
    mcp_servers: [],
  });
  const [selectedTools, setSelectedTools] = useState<string[]>([]);
  const [selectedMcpServers, setSelectedMcpServers] = useState<string[]>([]);
  const [selectedSkills, setSelectedSkills] = useState<{ skill_id: number; position: number }[]>([]);

  // Draft context entries for new agent creation before save
  const [draftContextEntries, setDraftContextEntries] = useState<{ id: number; text: string; tags: string[] }[]>([]);

  // Context entry modal / state
  const [editingContextEntry, setEditingContextEntry] = useState<AgentContextEntry | null>(null);
  const [newContextKey, setNewContextKey] = useState("");
  const [newContextValue, setNewContextValue] = useState("");
  const [isAddingContext, setIsAddingContext] = useState(false);

  // Sync state when agent loads
  useEffect(() => {
    if (agent) {
      setName(agent.name ?? "");
      setDescription(agent.description ?? "");
      setPrompt(agent.prompt ?? "");
      setGatewayModel(agent.model || "");
      setVisibility(agent.visibility ?? "shared");
      setIsOrchestrator(agent.is_orchestrator ?? false);
      setManifest((agent.manifest as AgentManifestData) ?? {
        agent_id: agent.name.toLowerCase().replace(/\s+/g, "-") || "custom-agent",
        display_name: agent.name || "Custom Agent",
        base_profile: "reactive_agent",
        capabilities: {
          planning: { enabled: false, router_thresholds: "default", max_retry_attempts: 3 },
          checkpoints: { enabled: false, gated_write_categories: [] },
          document_upload: { enabled: true, accepted_types: ["pdf", "docx", "xlsx", "csv", "txt", "md", "json", "png", "jpg", "jpeg", "webp", "gif", "svg"] },
          artifact_visibility: { enabled: true, link_resolution: true, diff_capture: true },
        },
        mcp_servers: [],
      });
      setSelectedTools((agent.tools ?? []).map((t) => t.tool_name));
      const mcpList = (agent.manifest as any)?.mcp_servers;
      if (Array.isArray(mcpList)) {
        setSelectedMcpServers(mcpList);
      } else {
        setSelectedMcpServers([]);
      }
      setSelectedSkills(
        (agent.skills ?? []).map((s: any, idx: number) => ({
          skill_id: s.skill_id,
          position: s.position ?? idx,
        }))
      );
    }
  }, [agent]);

  const isSaving = isCreating ? createMutation.isPending : updateMutation.isPending;

  const handleSave = async () => {
    if (!name.trim()) {
      toast.error("Agent name is required");
      setActiveTab("about");
      return;
    }

    const payload = {
      name: name.trim(),
      description: description.trim() || undefined,
      prompt: prompt.trim() || undefined,
      model: gatewayModel || undefined,
      visibility,
      is_orchestrator: isOrchestrator,
      manifest: {
        ...(manifest as any),
        mcp_servers: selectedMcpServers,
      },
      tools: selectedTools.map((t) => ({ tool_name: t })),
      skills: selectedSkills.map((s, idx) => ({ skill_id: s.skill_id, position: idx })),
    };

    try {
      if (isCreating) {
        const created = await createMutation.mutateAsync({ payload });
        if (draftContextEntries.length > 0) {
          for (const entry of draftContextEntries) {
            try {
              await createContextMutation.mutateAsync({
                agentId: created.id,
                payload: { text: entry.text, tags: entry.tags },
              });
            } catch {
              // best-effort
            }
          }
        }
        toast.success(`Agent "${created.name}" created successfully`);
        if (onSaveSuccess) {
          onSaveSuccess(created);
        } else if (isStandalonePage) {
          navigate(`/agents/${created.id}/chat`);
        } else if (onClose) {
          onClose();
        }
      } else {
        const updated = await updateMutation.mutateAsync({
          agentId: resolvedAgentId!,
          payload,
        });
        toast.success("Agent settings updated successfully");
        if (onSaveSuccess) {
          onSaveSuccess(updated);
        } else if (onClose) {
          onClose();
        }
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || "Failed to save agent settings");
    }
  };

  const toggleTool = (toolKey: string) => {
    setSelectedTools((prev) =>
      prev.includes(toolKey) ? prev.filter((k) => k !== toolKey) : [...prev, toolKey]
    );
  };

  // Tools Tab Search & Dropdown State
  const [toolSearchQuery, setToolSearchQuery] = useState("");
  const [isToolDropdownOpen, setIsToolDropdownOpen] = useState(false);
  const [expandedToolKeys, setExpandedToolKeys] = useState<Record<string, boolean>>({});
  const toolSearchRef = useRef<HTMLDivElement>(null);

  // MCP Tab Search & Dropdown State
  const [mcpSearchQuery, setMcpSearchQuery] = useState("");
  const [isMcpDropdownOpen, setIsMcpDropdownOpen] = useState(false);
  const [expandedMcpKeys, setExpandedMcpKeys] = useState<Record<string, boolean>>({});
  const mcpSearchRef = useRef<HTMLDivElement>(null);
  const mcpInputRef = useRef<HTMLInputElement>(null);

  // Close dropdown on click outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (toolSearchRef.current && !toolSearchRef.current.contains(event.target as Node)) {
        setIsToolDropdownOpen(false);
      }
      if (mcpSearchRef.current && !mcpSearchRef.current.contains(event.target as Node)) {
        setIsMcpDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleAddTool = (toolKey: string) => {
    if (!selectedTools.includes(toolKey)) {
      setSelectedTools((prev) => [...prev, toolKey]);
      setExpandedToolKeys((prev) => ({ ...prev, [toolKey]: false }));
    }
  };

  const handleRemoveTool = (toolKey: string) => {
    setSelectedTools((prev) => prev.filter((k) => k !== toolKey));
  };

  const toggleToolExpand = (toolKey: string) => {
    setExpandedToolKeys((prev) => ({
      ...prev,
      [toolKey]: !prev[toolKey],
    }));
  };

  // MCP Server Helpers
  const getMcpIdentifier = (server: MCPServer): string => {
    if (server.full_name) return server.full_name;
    if (server.catalog_name && server.schema_name) {
      return `${server.catalog_name}.${server.schema_name}.${server.name}`;
    }
    return server.name;
  };

  const findServerByKey = (mcpKey: string): MCPServer | undefined => {
    return externalMcpServers.find((s) => {
      const key = getMcpIdentifier(s);
      return key === mcpKey || s.name === mcpKey || String(s.id) === mcpKey || s.full_name === mcpKey;
    });
  };

  const getMcpDisplayParts = (mcpKey: string, server?: MCPServer) => {
    if (server?.catalog_name && server?.schema_name) {
      return {
        location: `${server.catalog_name}.${server.schema_name}`,
        name: server.name,
      };
    }
    if (mcpKey.includes(".")) {
      const parts = mcpKey.split(".");
      if (parts.length === 3) {
        return {
          location: `${parts[0]}.${parts[1]}`,
          name: parts[2],
        };
      } else if (parts.length === 2) {
        return {
          location: parts[0],
          name: parts[1],
        };
      }
    }
    return {
      location: null,
      name: server?.name || mcpKey,
    };
  };

  const handleAddMcpServer = (mcpKey: string) => {
    if (!selectedMcpServers.includes(mcpKey)) {
      setSelectedMcpServers((prev) => [...prev, mcpKey]);
      setExpandedMcpKeys((prev) => ({ ...prev, [mcpKey]: false }));
    }
  };

  const handleRemoveMcpServer = (mcpKey: string) => {
    setSelectedMcpServers((prev) => prev.filter((k) => k !== mcpKey));
  };

  const toggleMcpExpand = (mcpKey: string) => {
    setExpandedMcpKeys((prev) => ({
      ...prev,
      [mcpKey]: !prev[mcpKey],
    }));
  };

  const filteredExternalMcpServers = externalMcpServers.filter((server) => {
    const q = mcpSearchQuery.trim().toLowerCase();
    if (!q) return true;
    const idKey = getMcpIdentifier(server).toLowerCase();
    if (idKey.includes(q)) return true;
    if (server.name.toLowerCase().includes(q)) return true;
    if (server.description && server.description.toLowerCase().includes(q)) return true;
    if (server.command && server.command.toLowerCase().includes(q)) return true;
    if (server.endpoint_url && server.endpoint_url.toLowerCase().includes(q)) return true;
    if (server.server_type.toLowerCase().includes(q)) return true;
    if (
      server.cached_tools?.some(
        (t) =>
          t.name.toLowerCase().includes(q) ||
          (t.description && t.description.toLowerCase().includes(q))
      )
    ) {
      return true;
    }
    return false;
  });

  const filteredAvailableTools = AVAILABLE_TOOLS.filter((tool) => {
    const q = toolSearchQuery.trim().toLowerCase();
    if (!q) return true;
    if (tool.name.toLowerCase().includes(q)) return true;
    if (tool.key.toLowerCase().includes(q)) return true;
    if (tool.description.toLowerCase().includes(q)) return true;
    if (
      tool.atomicTools?.some(
        (at) =>
          at.name.toLowerCase().includes(q) ||
          at.key.toLowerCase().includes(q) ||
          at.description.toLowerCase().includes(q)
      )
    ) {
      return true;
    }
    return false;
  });

  const toggleSkill = (skillId: number) => {
    setSelectedSkills((prev) => {
      const exists = prev.some((s) => s.skill_id === skillId);
      if (exists) {
        return prev.filter((s) => s.skill_id !== skillId);
      } else {
        return [...prev, { skill_id: skillId, position: prev.length }];
      }
    });
  };

  const contextEntries = isCreating ? draftContextEntries : remoteContextEntries;

  const handleAddContext = async () => {
    if (!newContextKey.trim() || !newContextValue.trim()) return;
    if (isCreating) {
      setDraftContextEntries((prev) => [
        ...prev,
        { id: Date.now(), text: newContextValue.trim(), tags: [newContextKey.trim()] },
      ]);
      setNewContextKey("");
      setNewContextValue("");
      setIsAddingContext(false);
      toast.success("Context entry added to draft");
    } else if (resolvedAgentId) {
      try {
        await createContextMutation.mutateAsync({
          agentId: resolvedAgentId,
          payload: { text: newContextValue.trim(), tags: [newContextKey.trim()] },
        });
        setNewContextKey("");
        setNewContextValue("");
        setIsAddingContext(false);
        toast.success("Context entry added");
      } catch {
        toast.error("Failed to add context");
      }
    }
  };

  const handleDeleteContext = async (contextId: number) => {
    if (isCreating) {
      setDraftContextEntries((prev) => prev.filter((c) => c.id !== contextId));
      toast.success("Context entry removed");
    } else if (resolvedAgentId) {
      try {
        await deleteContextMutation.mutateAsync({ agentId: resolvedAgentId, entryId: contextId });
        toast.success("Context entry deleted");
      } catch {
        toast.error("Failed to delete context");
      }
    }
  };

  const tabIndex = customizationTabs.findIndex((t) => t.value === activeTab);
  const handlePrevTab = () => {
    if (tabIndex > 0) {
      setActiveTab(customizationTabs[tabIndex - 1].value);
    }
  };
  const handleNextTab = () => {
    if (tabIndex < customizationTabs.length - 1) {
      setActiveTab(customizationTabs[tabIndex + 1].value);
    }
  };

  if (isLoadingAgent) {
    return (
      <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", gap: 8, color: "#64748b", padding: 48 }}>
        <Loader2 size={18} className="spin" />
        <span style={{ fontSize: "0.85rem" }}>Loading agent settings…</span>
      </div>
    );
  }

  const renderTabContent = () => (
    <>
      {/* 1. About Tab (including Agent Execution Profile) */}
      {activeTab === "about" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 24, width: "100%" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 20, width: "100%" }}>
            <div className="form-group" style={{ width: "100%" }}>
                  <label className="form-label" style={{ fontWeight: 600, fontSize: "0.82rem" }}>
                    Agent Name *
                  </label>
                  <input
                    className="form-input"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. Data Analytics Agent"
                    style={{ fontSize: "0.85rem" }}
                  />
                </div>

                <div className="form-group">
                  <label className="form-label" style={{ fontWeight: 600, fontSize: "0.82rem" }}>
                    Description
                  </label>
                  <input
                    className="form-input"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Brief description of what this agent does"
                    style={{ fontSize: "0.85rem" }}
                  />
                </div>

                <div className="form-group">
                  <label className="form-label" style={{ fontWeight: 600, fontSize: "0.82rem" }}>
                    AI Gateway model
                  </label>
                  <select
                    className="form-select"
                    value={gatewayModel}
                    onChange={(e) => setGatewayModel(e.target.value)}
                    style={{ fontSize: "0.85rem" }}
                  >
                    <option value="">Workspace default</option>
                    {gatewayModels.map((model) => (
                      <option key={model.id} value={model.id}>
                        {model.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div style={{ display: "flex", gap: 20 }}>
                  <div className="form-group" style={{ flex: 1 }}>
                    <label className="form-label" style={{ fontWeight: 600, fontSize: "0.82rem" }}>
                      Visibility
                    </label>
                    <select
                      className="form-select"
                      value={visibility}
                      onChange={(e) => setVisibility(e.target.value as "shared" | "private")}
                      style={{ fontSize: "0.85rem" }}
                    >
                      <option value="shared">Shared with workspace</option>
                      <option value="private">Private to me</option>
                    </select>
                  </div>

                  <div className="form-group" style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center" }}>
                    <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: "0.82rem", fontWeight: 600, marginTop: 18 }}>
                      <input
                        type="checkbox"
                        checked={isOrchestrator}
                        onChange={(e) => setIsOrchestrator(e.target.checked)}
                      />
                      Enable as Orchestrator / Swarm Leader
                    </label>
                  </div>
                </div>
              </div>

              {/* Agent Execution Profile & Capabilities */}
              <div style={{ borderTop: "1px solid var(--color-border, #e5e7eb)", paddingTop: 20 }}>
                <div style={{ marginBottom: 12 }}>
                  <div style={{ fontWeight: 600, fontSize: "0.88rem", color: "#0f172a" }}>
                    Execution Profile & Capabilities
                  </div>
                  <div style={{ fontSize: "0.75rem", color: "#64748b", marginTop: 2 }}>
                    Configure execution profile (Reactive vs Build Agent), multi-step planning, checkpoints, and document uploads.
                  </div>
                </div>

                <AgentConfigPanel
                  manifest={manifest}
                  onChange={(nextManifest) => setManifest(nextManifest)}
                />
              </div>
            </div>
          )}

          {/* 2. Instruction Tab */}
        {activeTab === "instruction" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 16, width: "100%" }}>
            <div
              style={{
                padding: "12px 16px",
                borderRadius: 8,
                background: "#f8fafc",
                border: "1px solid #e2e8f0",
                display: "flex",
                alignItems: "flex-start",
                gap: 10,
                fontSize: "0.78rem",
                color: "#475569",
                width: "100%",
                boxSizing: "border-box",
              }}
            >
              <Info size={16} style={{ flexShrink: 0, marginTop: 2, color: "#2563eb" }} />
              <span>
                Instructions define the agent's persona, operational rules, response style, and specific domain workflows.
              </span>
            </div>

            <div className="form-group" style={{ width: "100%" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 6 }}>
                <label className="form-label" style={{ fontWeight: 600, fontSize: "0.82rem", margin: 0 }}>
                  System Prompt Instructions
                </label>
                <span style={{ fontSize: "0.72rem", color: "#94a3b8" }}>
                  Markdown supported
                </span>
              </div>
              <textarea
                className="form-input"
                rows={16}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="You are an expert AI assistant specialized in..."
                style={{
                  fontFamily: "ui-monospace, monospace",
                  fontSize: "0.82rem",
                  lineHeight: 1.5,
                  resize: "vertical",
                  width: "100%",
                  boxSizing: "border-box",
                }}
              />
            </div>
          </div>
        )}

        {/* 3. Tools */}
        {activeTab === "tools" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 18, width: "100%" }}>
            {/* Header & Tool Search Bar */}
            <div style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <label className="form-label" style={{ fontWeight: 600, fontSize: "0.82rem", margin: 0, color: "#1e293b" }}>
                  Agent Tools
                </label>
                <span style={{ fontSize: "0.72rem", color: "#64748b" }}>
                  {selectedTools.length} {selectedTools.length === 1 ? "tool" : "tools"} enabled
                </span>
              </div>

              {/* Search Bar with Dropdown */}
              <div ref={toolSearchRef} style={{ position: "relative", width: "100%" }}>
                <div style={{ position: "relative", display: "flex", alignItems: "center", width: "100%" }}>
                  <Search
                    size={15}
                    style={{
                      position: "absolute",
                      left: 12,
                      color: "#94a3b8",
                      pointerEvents: "none",
                    }}
                  />
                  <input
                    type="text"
                    className="form-input"
                    placeholder="Search and add tools (e.g. Notebook Manager, SQL Warehouse, Catalog)..."
                    value={toolSearchQuery}
                    onChange={(e) => {
                      setToolSearchQuery(e.target.value);
                      setIsToolDropdownOpen(true);
                    }}
                    onFocus={() => setIsToolDropdownOpen(true)}
                    style={{
                      paddingLeft: 34,
                      paddingRight: toolSearchQuery ? 30 : 12,
                      height: 36,
                      fontSize: "0.8rem",
                      background: "#ffffff",
                      border: "1px solid #e2e8f0",
                      borderRadius: 8,
                      width: "100%",
                      boxSizing: "border-box",
                    }}
                  />
                  {toolSearchQuery && (
                    <button
                      type="button"
                      className="btn-icon"
                      onClick={() => {
                        setToolSearchQuery("");
                      }}
                      style={{
                        position: "absolute",
                        right: 8,
                        color: "#94a3b8",
                        padding: 3,
                      }}
                    >
                      <X size={13} />
                    </button>
                  )}
                </div>

                {/* Dropdown Menu */}
                {isToolDropdownOpen && (
                  <div
                    style={{
                      position: "absolute",
                      top: "calc(100% + 4px)",
                      left: 0,
                      right: 0,
                      background: "#ffffff",
                      borderRadius: 8,
                      border: "1px solid #e2e8f0",
                      boxShadow: "0 10px 25px -5px rgba(0, 0, 0, 0.08), 0 8px 10px -6px rgba(0, 0, 0, 0.04)",
                      zIndex: 50,
                      maxHeight: 320,
                      overflowY: "auto",
                    }}
                  >
                    {filteredAvailableTools.length === 0 ? (
                      <div style={{ padding: "14px 16px", textAlign: "center", color: "#64748b", fontSize: "0.78rem" }}>
                        No tools matching "{toolSearchQuery}".
                      </div>
                    ) : (
                      <div style={{ display: "flex", flexDirection: "column", padding: "4px" }}>
                        {filteredAvailableTools.map((tool) => {
                          const isSelected = selectedTools.includes(tool.key);
                          return (
                            <div
                              key={tool.key}
                              onClick={() => {
                                if (isSelected) {
                                  handleRemoveTool(tool.key);
                                } else {
                                  handleAddTool(tool.key);
                                }
                              }}
                              style={{
                                padding: "9px 12px",
                                borderRadius: 6,
                                cursor: "pointer",
                                display: "flex",
                                alignItems: "flex-start",
                                justifyContent: "space-between",
                                gap: 12,
                                background: isSelected ? "#f1f5f9" : "transparent",
                                transition: "background 0.12s ease",
                              }}
                              onMouseEnter={(e) => {
                                if (!isSelected) e.currentTarget.style.background = "#f8fafc";
                              }}
                              onMouseLeave={(e) => {
                                if (!isSelected) e.currentTarget.style.background = "transparent";
                              }}
                            >
                              <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                                  <span style={{ fontWeight: 600, fontSize: "0.8rem", color: isSelected ? "#1e293b" : "#0f172a" }}>
                                    {tool.name}
                                  </span>
                                  {tool.atomicTools && tool.atomicTools.length > 0 && (
                                    <span style={{ fontSize: "0.66rem", color: "#475569", background: "#f1f5f9", padding: "1px 6px", borderRadius: 10, fontWeight: 500 }}>
                                      {tool.atomicTools.length} ops
                                    </span>
                                  )}
                                </div>
                                <div style={{ fontSize: "0.72rem", color: "#64748b", marginTop: 2, lineHeight: 1.35 }}>
                                  {tool.description}
                                </div>
                              </div>

                              <div style={{ flexShrink: 0, marginTop: 2 }}>
                                {isSelected ? (
                                  <span
                                    style={{
                                      display: "inline-flex",
                                      alignItems: "center",
                                      gap: 3,
                                      fontSize: "0.7rem",
                                      color: "#16a34a",
                                      fontWeight: 600,
                                      background: "#dcfce7",
                                      padding: "2px 7px",
                                      borderRadius: 5,
                                    }}
                                  >
                                    <Check size={11} /> Added
                                  </span>
                                ) : (
                                  <span
                                    style={{
                                      display: "inline-flex",
                                      alignItems: "center",
                                      gap: 3,
                                      fontSize: "0.7rem",
                                      color: "#2563eb",
                                      fontWeight: 600,
                                      background: "#eff6ff",
                                      padding: "2px 7px",
                                      borderRadius: 5,
                                    }}
                                  >
                                    <Plus size={11} /> Add
                                  </span>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>

            {/* Selected Tools List on the Page */}
            <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%" }}>
              {selectedTools.length === 0 ? (
                <div
                  style={{
                    padding: "28px 16px",
                    borderRadius: 8,
                    border: "1px dashed #cbd5e1",
                    background: "#fafafa",
                    textAlign: "center",
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    gap: 8,
                    width: "100%",
                    boxSizing: "border-box",
                  }}
                >
                  <Wrench size={20} style={{ color: "#94a3b8" }} />
                  <div style={{ fontSize: "0.8rem", fontWeight: 500, color: "#475569" }}>
                    No tools attached yet
                  </div>
                  <div style={{ fontSize: "0.73rem", color: "#94a3b8", maxWidth: 360 }}>
                    Click the search bar above to browse and attach tools like Notebook Manager, SQL Warehouse, or Catalog Manager.
                  </div>
                </div>
              ) : (
                selectedTools.map((toolKey) => {
                  const tool = getAvailableTool(toolKey) || {
                    key: toolKey,
                    name: toolKey,
                    description: "Custom registered tool.",
                    atomicTools: [],
                  };
                  const isExpanded = !!expandedToolKeys[toolKey];
                  const hasAtomicTools = tool.atomicTools && tool.atomicTools.length > 0;

                  return (
                    <div
                      key={toolKey}
                      style={{
                        borderRadius: 8,
                        border: "1px solid #e2e8f0",
                        background: "#ffffff",
                        boxShadow: "0 1px 2px rgba(0,0,0,0.02)",
                        overflow: "hidden",
                        transition: "border-color 0.15s ease",
                        width: "100%",
                        boxSizing: "border-box",
                      }}
                    >
                      <div
                        style={{
                          padding: "12px 14px",
                          display: "flex",
                          alignItems: "flex-start",
                          justifyContent: "space-between",
                          gap: 12,
                          background: "#ffffff",
                          borderBottom: isExpanded ? "1px solid #f1f5f9" : "none",
                          cursor: hasAtomicTools ? "pointer" : "default",
                          userSelect: "none",
                        }}
                        onClick={() => {
                          if (hasAtomicTools) toggleToolExpand(toolKey);
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "flex-start", gap: 10, flex: 1, minWidth: 0 }}>
                          {hasAtomicTools ? (
                            <span
                              style={{
                                color: "#64748b",
                                marginTop: 2,
                                display: "inline-flex",
                                alignItems: "center",
                                flexShrink: 0,
                              }}
                            >
                              {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                            </span>
                          ) : (
                            <div style={{ width: 15, flexShrink: 0 }} />
                          )}

                          <div style={{ display: "flex", flexDirection: "column", gap: 3, flex: 1, minWidth: 0 }}>
                            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                              <span style={{ fontWeight: 600, fontSize: "0.84rem", color: "#0f172a" }}>
                                {tool.name}
                              </span>
                              {hasAtomicTools && (
                                <span
                                  style={{
                                    fontSize: "0.66rem",
                                    padding: "1px 6px",
                                    borderRadius: 10,
                                    background: "#f1f5f9",
                                    color: "#475569",
                                    fontWeight: 500,
                                  }}
                                >
                                  {tool.atomicTools!.length} operations
                                </span>
                              )}
                            </div>
                            <div style={{ fontSize: "0.75rem", color: "#64748b", lineHeight: 1.35 }}>
                              {tool.description}
                            </div>
                          </div>
                        </div>

                        <div style={{ display: "flex", alignItems: "center", flexShrink: 0, marginTop: 1 }}>
                          <button
                            type="button"
                            className="btn-icon"
                            style={{ color: "#94a3b8", padding: 3 }}
                            title="Remove tool"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleRemoveTool(toolKey);
                            }}
                            onMouseEnter={(e) => (e.currentTarget.style.color = "#ef4444")}
                            onMouseLeave={(e) => (e.currentTarget.style.color = "#94a3b8")}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </div>

                      {/* Expanded Atomic Operations - Simple Readable UI with horizontal dividers */}
                      {isExpanded && hasAtomicTools && (
                        <div style={{ background: "#ffffff", padding: "8px 16px 12px 39px" }}>
                          <div style={{ display: "flex", flexDirection: "column" }}>
                            {tool.atomicTools!.map((at, idx) => (
                              <div
                                key={at.key}
                                style={{
                                  display: "flex",
                                  flexDirection: "column",
                                  gap: 2,
                                  paddingTop: idx === 0 ? 4 : 8,
                                  paddingBottom: idx === tool.atomicTools!.length - 1 ? 4 : 8,
                                  borderTop: idx === 0 ? "none" : "1px solid #f1f5f9",
                                }}
                              >
                                <div style={{ fontSize: "0.78rem", fontWeight: 600, color: "#1e293b" }}>
                                  {at.name}
                                </div>
                                <div style={{ fontSize: "0.72rem", color: "#64748b", lineHeight: 1.35 }}>
                                  {at.description}
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}

        {/* 4. External MCP Servers */}
        {activeTab === "mcp" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 18, width: "100%" }}>
            {/* Header & MCP Search Bar */}
            <div style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div>
                  <label className="form-label" style={{ fontWeight: 600, fontSize: "0.82rem", margin: 0, color: "#1e293b" }}>
                    External MCP Servers
                  </label>
                  <div style={{ fontSize: "0.73rem", color: "#64748b", marginTop: 2 }}>
                    Attach external Model Context Protocol tool servers (Remote SSE or Subprocess) to grant live tool execution and data connectivity.
                  </div>
                </div>
                <span style={{ fontSize: "0.72rem", color: "#64748b" }}>
                  {selectedMcpServers.length} {selectedMcpServers.length === 1 ? "server" : "servers"} attached
                </span>
              </div>

              {/* Search Bar with Dropdown */}
              <div ref={mcpSearchRef} style={{ position: "relative", width: "100%" }}>
                <div style={{ position: "relative", display: "flex", alignItems: "center", width: "100%" }}>
                  <Search
                    size={15}
                    style={{
                      position: "absolute",
                      left: 12,
                      color: "#94a3b8",
                      pointerEvents: "none",
                    }}
                  />
                  <input
                    ref={mcpInputRef}
                    type="text"
                    className="form-input"
                    placeholder="Search external MCP servers (e.g. postgres_mcp, github, remote sse)..."
                    value={mcpSearchQuery}
                    onChange={(e) => {
                      setMcpSearchQuery(e.target.value);
                      setIsMcpDropdownOpen(true);
                    }}
                    onFocus={() => setIsMcpDropdownOpen(true)}
                    style={{
                      paddingLeft: 34,
                      paddingRight: mcpSearchQuery ? 30 : 12,
                      height: 36,
                      fontSize: "0.8rem",
                      background: "#ffffff",
                      border: "1px solid #e2e8f0",
                      borderRadius: 8,
                      width: "100%",
                      boxSizing: "border-box",
                    }}
                  />
                  {mcpSearchQuery && (
                    <button
                      type="button"
                      className="btn-icon"
                      onClick={() => {
                        setMcpSearchQuery("");
                      }}
                      style={{
                        position: "absolute",
                        right: 8,
                        color: "#94a3b8",
                        padding: 3,
                      }}
                    >
                      <X size={13} />
                    </button>
                  )}
                </div>

                {/* Dropdown Menu */}
                {isMcpDropdownOpen && (
                  <div
                    style={{
                      position: "absolute",
                      top: "calc(100% + 4px)",
                      left: 0,
                      right: 0,
                      background: "#ffffff",
                      borderRadius: 8,
                      border: "1px solid #e2e8f0",
                      boxShadow: "0 10px 25px -5px rgba(0, 0, 0, 0.08), 0 8px 10px -6px rgba(0, 0, 0, 0.04)",
                      zIndex: 50,
                      maxHeight: 320,
                      overflowY: "auto",
                    }}
                  >
                    {externalMcpServers.length === 0 ? (
                      <div style={{ padding: "16px 18px", textAlign: "center", color: "#64748b", fontSize: "0.78rem" }}>
                        No external MCP servers registered in AI Gateway.
                      </div>
                    ) : filteredExternalMcpServers.length === 0 ? (
                      <div style={{ padding: "14px 16px", textAlign: "center", color: "#64748b", fontSize: "0.78rem" }}>
                        No MCP servers matching "{mcpSearchQuery}".
                      </div>
                    ) : (
                      <div style={{ display: "flex", flexDirection: "column", padding: "4px" }}>
                        {filteredExternalMcpServers.map((server) => {
                          const mcpKey = getMcpIdentifier(server);
                          const isSelected = selectedMcpServers.includes(mcpKey) || selectedMcpServers.includes(server.name) || selectedMcpServers.includes(String(server.id));
                          const { location, name: serverName } = getMcpDisplayParts(mcpKey, server);

                          return (
                            <div
                              key={server.id}
                              onClick={() => {
                                if (isSelected) {
                                  handleRemoveMcpServer(mcpKey);
                                  handleRemoveMcpServer(server.name);
                                  handleRemoveMcpServer(String(server.id));
                                } else {
                                  handleAddMcpServer(mcpKey);
                                }
                              }}
                              style={{
                                padding: "8px 12px",
                                borderRadius: 6,
                                cursor: "pointer",
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "space-between",
                                gap: 12,
                                background: isSelected ? "#f1f5f9" : "transparent",
                                transition: "background 0.12s ease",
                              }}
                              onMouseEnter={(e) => {
                                if (!isSelected) e.currentTarget.style.background = "#f8fafc";
                              }}
                              onMouseLeave={(e) => {
                                if (!isSelected) e.currentTarget.style.background = "transparent";
                              }}
                            >
                              <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0, flex: 1 }}>
                                <Database size={13} style={{ color: "#64748b", flexShrink: 0 }} />
                                <div style={{ fontSize: "0.8rem", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                                  {location ? (
                                    <>
                                      <span style={{ fontWeight: 600, color: "#0f172a" }}>{location}.</span>
                                      <span style={{ fontWeight: 400, color: "#64748b" }}>{serverName}</span>
                                    </>
                                  ) : (
                                    <span style={{ fontWeight: 400, color: "#64748b" }}>{serverName}</span>
                                  )}
                                </div>
                              </div>

                              <div style={{ flexShrink: 0 }}>
                                {isSelected ? (
                                  <span
                                    style={{
                                      display: "inline-flex",
                                      alignItems: "center",
                                      gap: 3,
                                      fontSize: "0.7rem",
                                      color: "#16a34a",
                                      fontWeight: 600,
                                      background: "#dcfce7",
                                      padding: "2px 7px",
                                      borderRadius: 5,
                                    }}
                                  >
                                    <Check size={11} /> Attached
                                  </span>
                                ) : (
                                  <span
                                    style={{
                                      display: "inline-flex",
                                      alignItems: "center",
                                      gap: 3,
                                      fontSize: "0.7rem",
                                      color: "#2563eb",
                                      fontWeight: 600,
                                      background: "#eff6ff",
                                      padding: "2px 7px",
                                      borderRadius: 5,
                                    }}
                                  >
                                    <Plus size={11} /> Attach
                                  </span>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>

            {/* Selected MCP Servers List on the Page */}
            <div style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%" }}>
              {selectedMcpServers.length === 0 ? (
                <div
                  style={{
                    padding: "32px 16px",
                    borderRadius: 8,
                    border: "1px dashed #cbd5e1",
                    background: "#fafafa",
                    textAlign: "center",
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    gap: 10,
                    width: "100%",
                    boxSizing: "border-box",
                  }}
                >
                  <Server size={22} style={{ color: "#94a3b8" }} />
                  <div style={{ fontSize: "0.8rem", fontWeight: 500, color: "#475569" }}>
                    No external MCP servers attached yet
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      setIsMcpDropdownOpen(true);
                      mcpInputRef.current?.focus();
                    }}
                    style={{ fontSize: "0.78rem", height: 30, padding: "0 12px", marginTop: 2 }}
                  >
                    <Plus size={13} /> Add MCP Server
                  </button>
                </div>
              ) : (
                selectedMcpServers.map((mcpKey) => {
                  const server = findServerByKey(mcpKey);
                  const { location, name: serverName } = getMcpDisplayParts(mcpKey, server);

                  return (
                    <div
                      key={mcpKey}
                      style={{
                        borderRadius: 8,
                        border: "1px solid #e2e8f0",
                        background: "#ffffff",
                        boxShadow: "0 1px 2px rgba(0,0,0,0.02)",
                        padding: "10px 14px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 12,
                        width: "100%",
                        boxSizing: "border-box",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0, flex: 1 }}>
                        <Database size={14} style={{ color: "#2563eb", flexShrink: 0 }} />
                        <div style={{ fontSize: "0.82rem", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                          {location ? (
                            <>
                              <span style={{ fontWeight: 600, color: "#0f172a" }}>{location}.</span>
                              <span style={{ fontWeight: 400, color: "#64748b" }}>{serverName}</span>
                            </>
                          ) : (
                            <span style={{ fontWeight: 400, color: "#64748b" }}>{serverName}</span>
                          )}
                        </div>
                      </div>

                      <button
                        type="button"
                        className="btn-icon"
                        style={{ color: "#94a3b8", padding: 3, flexShrink: 0 }}
                        title="Remove MCP server"
                        onClick={() => {
                          handleRemoveMcpServer(mcpKey);
                          if (server) {
                            handleRemoveMcpServer(server.name);
                            handleRemoveMcpServer(String(server.id));
                          }
                        }}
                        onMouseEnter={(e) => (e.currentTarget.style.color = "#ef4444")}
                        onMouseLeave={(e) => (e.currentTarget.style.color = "#94a3b8")}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}

        {/* 5. Skills */}
        {activeTab === "skills" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 16, width: "100%" }}>
            <p style={{ fontSize: "0.8rem", color: "#64748b", margin: 0 }}>
              Attach specialized domain skills and workflows to enrich the agent's capabilities.
            </p>

            {allSkills.length === 0 ? (
              <div style={{ padding: "32px 16px", textAlign: "center", color: "#94a3b8", fontSize: "0.8rem", width: "100%" }}>
                No skills available yet.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%" }}>
                {allSkills.map((skill) => {
                  const isAttached = selectedSkills.some((s) => s.skill_id === skill.id);
                  return (
                    <div
                      key={skill.id}
                      onClick={() => toggleSkill(skill.id)}
                      style={{
                        padding: "12px 16px",
                        borderRadius: 8,
                        border: isAttached ? "1px solid #2563eb" : "1px solid var(--color-border, #e5e7eb)",
                        background: isAttached ? "rgba(37,99,235,0.03)" : "#ffffff",
                        cursor: "pointer",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 12,
                        transition: "all 0.15s ease",
                        width: "100%",
                        boxSizing: "border-box",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        <BookOpen size={16} color={isAttached ? "#2563eb" : "#64748b"} />
                        <div>
                          <div style={{ fontSize: "0.83rem", fontWeight: 600, color: isAttached ? "#1d4ed8" : "#1e293b" }}>
                            {skill.name}
                          </div>
                          <div style={{ fontSize: "0.73rem", color: "#64748b", marginTop: 2 }}>
                            {skill.description}
                          </div>
                        </div>
                      </div>

                      <button
                        type="button"
                        className={`btn ${isAttached ? "btn-secondary" : "btn-primary"}`}
                        style={{ height: 28, fontSize: "0.72rem", padding: "0 10px" }}
                        onClick={(e) => {
                          e.stopPropagation();
                          toggleSkill(skill.id);
                        }}
                      >
                        {isAttached ? <Check size={12} /> : <Plus size={12} />}
                        {isAttached ? "Attached" : "Attach"}
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* 5. Context */}
        {activeTab === "context" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 16, width: "100%" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div>
                <div style={{ fontWeight: 600, fontSize: "0.85rem", color: "#0f172a" }}>Agent Context Knowledge</div>
                <p style={{ fontSize: "0.78rem", color: "#64748b", margin: "2px 0 0" }}>
                  Add key-value instructions and domain rules injected into the agent's prompt context.
                </p>
              </div>
              {!isAddingContext && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setIsAddingContext(true)}
                  style={{ fontSize: "0.78rem", height: 30, padding: "0 10px" }}
                >
                  <Plus size={13} /> Add Context Entry
                </button>
              )}
            </div>

            {isAddingContext && (
              <div style={{ padding: 14, border: "1px solid #2563eb", borderRadius: 8, background: "#f8fafc", display: "flex", flexDirection: "column", gap: 10, width: "100%", boxSizing: "border-box" }}>
                <input
                  className="form-input"
                  placeholder="Context Key (e.g. business_rules)"
                  value={newContextKey}
                  onChange={(e) => setNewContextKey(e.target.value)}
                  style={{ fontSize: "0.8rem", width: "100%", boxSizing: "border-box" }}
                />
                <textarea
                  className="form-input"
                  placeholder="Context Value / Instructions"
                  rows={3}
                  value={newContextValue}
                  onChange={(e) => setNewContextValue(e.target.value)}
                  style={{ fontSize: "0.8rem", width: "100%", boxSizing: "border-box" }}
                />
                <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                  <button type="button" className="btn btn-secondary" style={{ height: 28, fontSize: "0.75rem" }} onClick={() => setIsAddingContext(false)}>
                    Cancel
                  </button>
                  <button type="button" className="btn btn-primary" style={{ height: 28, fontSize: "0.75rem" }} onClick={handleAddContext}>
                    Add Entry
                  </button>
                </div>
              </div>
            )}

            {contextEntries.length === 0 && !isAddingContext ? (
              <div style={{ padding: "32px 16px", textAlign: "center", color: "#94a3b8", fontSize: "0.8rem", width: "100%" }}>
                No context entries configured yet.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%" }}>
                {contextEntries.map((c) => (
                  <div
                    key={c.id}
                    style={{
                      padding: "12px 14px",
                      border: "1px solid var(--color-border, #e5e7eb)",
                      borderRadius: 8,
                      background: "#ffffff",
                      display: "flex",
                      alignItems: "flex-start",
                      justifyContent: "space-between",
                      gap: 12,
                      width: "100%",
                      boxSizing: "border-box",
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontWeight: 600, fontSize: "0.8rem", color: "#1e293b", fontFamily: "monospace" }}>{c.tags?.[0] || 'context'}</div>
                      <div style={{ fontSize: "0.75rem", color: "#64748b", marginTop: 4, whiteSpace: "pre-wrap" }}>{c.text}</div>
                    </div>
                    <div style={{ display: "flex", gap: 4 }}>
                      <button
                        type="button"
                        className="btn-icon"
                        style={{ color: "#ef4444", padding: 4 }}
                        onClick={() => handleDeleteContext(c.id)}
                        title="Delete entry"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
    </>
  );

  // Slide-over Side Panel Drawer View (matching chat interface & secondary sidebar style)
  if (isDrawer) {
    return (
      <div
        style={{
          position: "fixed",
          inset: 0,
          background: "rgba(15, 23, 42, 0.35)",
          backdropFilter: "blur(2px)",
          zIndex: 1000,
          display: "flex",
          justifyContent: "flex-end",
          animation: "fadeIn 0.15s ease-out",
        }}
        onClick={(e) => {
          if (e.target === e.currentTarget && onClose) onClose();
        }}
      >
        <aside
          style={{
            width: "min(780px, 100vw)",
            height: "100%",
            background: "#ffffff",
            boxShadow: "-4px 0 24px rgba(0, 0, 0, 0.12)",
            display: "flex",
            flexDirection: "column",
            position: "relative",
            zIndex: 1001,
            overflow: "hidden",
            animation: "slideInRight 0.2s cubic-bezier(0.16, 1, 0.3, 1)",
            borderLeft: "1px solid var(--color-border, #e2e8f0)",
          }}
          onClick={(e) => e.stopPropagation()}
        >
          {/* Drawer Header matching chat secondary header */}
          <div
            style={{
              padding: "10px 18px",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
              background: "#ffffff",
              flexShrink: 0,
              minHeight: 46,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0, flex: 1 }}>
              <Bot size={16} color="var(--color-primary, #2563eb)" style={{ flexShrink: 0 }} />
              <h2
                style={{
                  margin: 0,
                  fontSize: "0.92rem",
                  fontWeight: 600,
                  color: "#0f172a",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                {isCreating ? "New Agent" : (name || agent?.name || "Agent")}
              </h2>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
              {onClose && (
                <button
                  type="button"
                  onClick={onClose}
                  style={{
                    background: "none",
                    border: "none",
                    cursor: "pointer",
                    padding: "5px",
                    color: "#64748b",
                    borderRadius: 6,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    transition: "all 0.15s ease",
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.color = "#0f172a";
                    e.currentTarget.style.background = "#f1f5f9";
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.color = "#64748b";
                    e.currentTarget.style.background = "none";
                  }}
                  title="Close"
                >
                  <X size={16} />
                </button>
              )}
            </div>
          </div>

          {/* Page Tabs in Drawer */}
          <div
            style={{
              padding: "0 18px",
              background: "#ffffff",
              borderBottom: "1px solid var(--color-border, #e2e8f0)",
              flexShrink: 0,
            }}
          >
            <PageTabs
              tabs={customizationTabs}
              value={activeTab}
              onChange={(val) => setActiveTab(val as CustomizationTab)}
              style={{ margin: 0, borderBottom: "none", gap: 20 }}
            />
          </div>

          {/* Drawer Body (Scrollable) */}
          <div style={{ flex: 1, overflowY: "auto", padding: "20px 24px 36px" }}>
            <div style={{ width: "100%" }}>
              {renderTabContent()}
            </div>
          </div>

          {/* Sticky Drawer Footer */}
          <div
            style={{
              padding: "12px 18px",
              borderTop: "1px solid var(--color-border, #e2e8f0)",
              background: "#f8fafc",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexShrink: 0,
              zIndex: 10,
            }}
          >
            <div style={{ display: "flex", gap: 8 }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => (onClose ? onClose() : navigate("/agents"))}
                style={{ fontSize: "0.8rem", height: 34, padding: "0 14px", borderRadius: 6 }}
              >
                Cancel
              </button>
              {tabIndex > 0 && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handlePrevTab}
                  style={{ fontSize: "0.8rem", height: 34, padding: "0 14px", borderRadius: 6 }}
                >
                  <ArrowLeft size={13} /> Back
                </button>
              )}
            </div>

            <div style={{ display: "flex", gap: 8 }}>
              {tabIndex < customizationTabs.length - 1 && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handleNextTab}
                  style={{ fontSize: "0.8rem", height: 34, padding: "0 14px", borderRadius: 6 }}
                >
                  Next <ArrowRight size={13} />
                </button>
              )}
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleSave}
                disabled={isSaving || !name.trim()}
                style={{
                  fontSize: "0.8rem",
                  height: 34,
                  padding: "0 16px",
                  borderRadius: 6,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                }}
              >
                {isSaving ? <Loader2 size={13} className="spin" /> : isCreating ? <Plus size={13} /> : <Save size={13} />}
                {isSaving ? "Saving…" : isCreating ? "Create & Open Chat" : "Save Changes"}
              </button>
            </div>
          </div>
        </aside>
      </div>
    );
  }

  // Standalone full page view (for /agents/new, /agents/create, /agents/:agentId/builder)
  if (isStandalonePage) {
    return (
      <div className="page-section" style={{ maxWidth: 840, width: "100%", margin: "0 auto", paddingBottom: 60 }}>
        {/* Breadcrumb */}
        <div className="asset-import-breadcrumb" aria-label="Breadcrumb" style={{ marginBottom: 8 }}>
          <span onClick={() => navigate("/agents")} style={{ cursor: "pointer", color: "var(--color-primary)" }}>Agents</span>
          <span>/</span>
          <span className="asset-breadcrumb-current">{isCreating ? "New Agent" : `Edit Agent: ${agent?.name ?? "..."}`}</span>
        </div>

        {/* Page Header */}
        <div className="page-header" style={{ marginBottom: 20 }}>
          <div>
            <h1 className="page-title">{isCreating ? "New Agent" : (name || agent?.name || "Agent")}</h1>
          </div>
        </div>

        {/* Page Tabs */}
        <div style={{ marginBottom: 24, width: "100%", borderBottom: "1px solid var(--color-border, #e2e8f0)" }}>
          <PageTabs
            tabs={customizationTabs}
            value={activeTab}
            onChange={(val) => setActiveTab(val as CustomizationTab)}
            style={{ margin: 0, borderBottom: "none", gap: 20 }}
          />
        </div>

        {/* Tab Content Area */}
        <div style={{ width: "100%", minHeight: 400 }}>
          {renderTabContent()}
        </div>

        {/* Footer Navigation Bar */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginTop: 32,
            paddingTop: 20,
            borderTop: "1px solid var(--color-border, #e2e8f0)",
            width: "100%",
          }}
        >
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn btn-secondary" type="button" onClick={() => (onClose ? onClose() : navigate("/agents"))}>
              Cancel
            </button>
            {tabIndex > 0 && (
              <button className="btn btn-secondary" type="button" onClick={handlePrevTab}>
                <ArrowLeft size={14} /> Back
              </button>
            )}
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            {tabIndex < customizationTabs.length - 1 && (
              <button className="btn btn-secondary" type="button" onClick={handleNextTab}>
                Next <ArrowRight size={14} />
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleSave}
              disabled={isSaving || !name.trim()}
            >
              {isSaving ? <Loader2 size={14} className="spin" /> : isCreating ? <Plus size={14} /> : <Save size={14} />}
              {isSaving ? "Saving…" : isCreating ? "Create & Open Chat" : "Save Changes"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Embedded view (e.g. inside AgentChatPage when clicking Customizations)
  return (
    <div
      style={{
        flex: 1,
        display: "flex",
        flexDirection: "column",
        height: "100%",
        background: "#ffffff",
        overflow: "hidden",
      }}
    >
      {/* Top Tabs & Action Row */}
      <div
        style={{
          padding: "16px 28px 8px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 16,
          background: "#ffffff",
          borderBottom: "1px solid var(--color-border, #f1f5f9)",
        }}
      >
        <div style={{ flex: 1, minWidth: 0 }}>
          <PageTabs
            tabs={customizationTabs}
            value={activeTab}
            onChange={(val) => setActiveTab(val as CustomizationTab)}
            style={{ margin: 0, borderBottom: "none", gap: 20 }}
          />
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
          {onClose && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onClose}
              style={{ fontSize: "0.8rem", height: 32, padding: "0 12px" }}
            >
              Back to Chat
            </button>
          )}
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleSave}
            disabled={isSaving || !name.trim()}
            style={{ fontSize: "0.8rem", display: "flex", alignItems: "center", gap: 6, height: 32, padding: "0 14px" }}
          >
            {isSaving ? <Loader2 size={14} className="spin" /> : <Save size={14} />}
            {isSaving ? "Saving…" : "Save Changes"}
          </button>
        </div>
      </div>

      {/* Content Area */}
      <div style={{ flex: 1, overflowY: "auto", padding: "24px 28px 48px" }}>
        <div style={{ maxWidth: 840, width: "100%", margin: "0 auto" }}>
          {renderTabContent()}
        </div>
      </div>
    </div>
  );
};
