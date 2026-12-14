import { useParams } from "react-router-dom";
import { useScopedNavigate } from "@/lib/appNavigation";
import { SkillPackageEditor } from "@/modules/agents/components/SkillPackageEditor";
import { useSkill } from "@/modules/agents/hooks/useSkills";
import "./skill-builder.css";

export default function SkillBuilderPage() {
  const { skillId: skillIdParam } = useParams();
  const navigate = useScopedNavigate();
  const isNew = skillIdParam === "new";
  const skillId = isNew ? null : Number(skillIdParam);
  const validId = skillId != null && Number.isFinite(skillId) ? skillId : null;
  const detail = useSkill(validId);
  const title = isNew ? "New skill" : detail.data?.name || "Skill";

  const backToSkills = () => navigate("/ai-gateway?tab=skills");

  return (
    <div className="skill-builder-page">
      {!isNew && validId == null ? (
        <div className="table-empty">This skill link is not valid.</div>
      ) : (
        <SkillPackageEditor
          key={isNew ? "new" : String(validId)}
          skillId={validId}
          leading={
            <nav className="dbx-header-breadcrumbs" aria-label="Breadcrumb">
              <button type="button" className="dbx-breadcrumb-item" onClick={() => navigate("/ai-gateway")}>AI Gateway</button>
              <span className="dbx-breadcrumb-sep">/</span>
              <button type="button" className="dbx-breadcrumb-item" onClick={backToSkills}>Skills</button>
              <span className="dbx-breadcrumb-sep">/</span>
              <span className="dbx-breadcrumb-current">{title}</span>
            </nav>
          }
          onSaved={(skill) => {
            if (isNew) navigate(`/ai-gateway/skills/${skill.id}`, { replace: true });
          }}
        />
      )}
    </div>
  );
}
