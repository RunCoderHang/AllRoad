"use client";

const CONTENT = {
  knowledge: {
    title: "知识库（即将上线）",
    desc: "外接 RAGFlow 等知识库连接器，让智能体在对话中检索你的私有资料。",
    features: ["连接外部知识库", "对话时自动检索增强", "密钥加密存储与连通性测试"],
    note: "知识库功能正在开发中，即将上线。上线后可在智能体与技能中关联知识库。",
  },
};

export default function Placeholder({ view }: { view: "knowledge" }) {
  const c = CONTENT[view];
  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head"><h2>{c.title}</h2></div>
        <p className="view-desc">{c.desc}</p>
        <div className="placeholder">
          <div style={{ fontSize: 15, color: "var(--text)", marginBottom: 8 }}>🚧 即将上线</div>
          <div style={{ marginBottom: 12 }}>{c.note}</div>
          <div className="chip-row" style={{ justifyContent: "center" }}>
            {c.features.map((f) => (
              <span key={f} className="tag">{f}</span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
