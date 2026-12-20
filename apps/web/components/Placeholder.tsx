"use client";

const CONTENT = {
  knowledge: {
    title: "知识库（外接）",
    desc: "外接 RAGFlow 等知识库连接器：endpoint 可空预留、密钥加密存储、支持连通性测试与检索。",
    endpoints: ["GET /v1/knowledge-bases", "POST /v1/knowledge/retrieve", "GET/POST/PATCH/DELETE /v1/knowledge-connectors"],
    note: "后端 Knowledge 接口与 RAGFlow 适配器尚未实现（M6 里程碑），本页为占位。",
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
