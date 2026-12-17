"use client";

import type { View } from "./Sidebar";

const CONTENT: Record<string, { title: string; desc: string; endpoints: string[]; note: string }> = {
  agents: {
    title: "智能体",
    desc: "多智能体（人设 / 结构化示例 / 工具白名单 / 技能 / 知识库 / 默认模型）是产品的一等公民。",
    endpoints: ["GET/POST /v1/agents", "GET/PATCH/DELETE /v1/agents/{id}", "POST/DELETE /v1/agents/{id}/favorite"],
    note: "后端 Agents 接口尚未实现（契约已定义），本页为占位；会话目前已支持绑定 agent_id 并在对话时读取其 system_prompt。",
  },
  skills: {
    title: "技能",
    desc: "独立可复用的技能包（提示词 + 工具 + 知识库 + 可选模型），可被多个智能体复用。",
    endpoints: ["GET/POST /v1/skills", "PATCH/DELETE /v1/skills/{id}"],
    note: "后端 Skills 接口尚未实现（契约已定义），本页为占位。",
  },
  knowledge: {
    title: "知识库（外接）",
    desc: "外接 RAGFlow 等知识库连接器：endpoint 可空预留、密钥加密存储、支持连通性测试与检索。",
    endpoints: ["GET /v1/knowledge-bases", "POST /v1/knowledge/retrieve", "GET/POST/PATCH/DELETE /v1/knowledge-connectors"],
    note: "后端 Knowledge 接口与 RAGFlow 适配器尚未实现（M6 里程碑），本页为占位。",
  },
};

export default function Placeholder({ view }: { view: Exclude<View, "chat" | "models" | "devices" | "settings"> }) {
  const c = CONTENT[view];
  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head"><h2>{c.title}</h2></div>
        <p className="view-desc">{c.desc}</p>
        <div className="placeholder">
          <div style={{ fontSize: 15, color: "var(--text)", marginBottom: 8 }}>🚧 页面占位（后端接口待接入）</div>
          <div style={{ marginBottom: 12 }}>{c.note}</div>
          <div className="chip-row" style={{ justifyContent: "center" }}>
            {c.endpoints.map((e) => (
              <span key={e} className="tag">{e}</span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
