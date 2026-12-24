"use client";

import { useState } from "react";
import { endpoints } from "@/lib/api";
import { errorMessage } from "@/lib/errors";

type Kind = "agent_intro" | "agent_prompt" | "skill_intro" | "skill_prompt";

type Props = {
  kind: Kind;
  name: string;
  currentText: string;
  description?: string;
  onApply: (text: string) => void;
  onToast: (text: string, error?: boolean) => void;
};

export default function AiOptimizeButton({ kind, name, currentText, description, onApply, onToast }: Props) {
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ original: string; text: string } | null>(null);

  const generate = async (regen: boolean) => {
    setBusy(true);
    try {
      const res = await endpoints.aiOptimize({
        kind,
        name,
        current_text: regen && preview ? preview.text : currentText,
        description: description || "",
      });
      const text = (res.text || "").trim();
      if (!text) {
        onToast("模型未返回内容，请稍后重试", true);
        return;
      }
      if (regen || currentText.trim()) {
        setPreview({ original: currentText, text });
      } else {
        onApply(text);
        onToast(`已生成内容（${res.model}），可继续编辑`);
      }
    } catch (e) {
      onToast(errorMessage(e, "优化失败，请稍后重试"), true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        type="button"
        className="btn ghost sm"
        onClick={() => void generate(false)}
        disabled={busy}
        title="调用模型优化当前内容"
      >
        {busy ? "优化中…" : "✨ 模型优化"}
      </button>
      {preview && (
        <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setPreview(null)}>
          <div className="modal wide" role="dialog" aria-modal="true" aria-label="模型优化结果">
            <div className="modal-head">
              <div className="card-title">模型优化结果</div>
            </div>
            <div className="modal-body">
              {preview.original.trim() && (
                <div className="field">
                  <label>原文</label>
                  <div
                    className="hint"
                    style={{
                      whiteSpace: "pre-wrap",
                      maxHeight: 120,
                      overflow: "auto",
                      padding: "8px 10px",
                      border: "1px solid rgba(128,128,128,0.25)",
                      borderRadius: 8,
                    }}
                  >
                    {preview.original}
                  </div>
                </div>
              )}
              <div className="field">
                <label htmlFor="ai-optimize-result">优化后（可直接编辑）</label>
                <textarea
                  id="ai-optimize-result"
                  className="textarea"
                  rows={kind.endsWith("_prompt") ? 10 : 3}
                  value={preview.text}
                  onChange={(e) => setPreview((p) => (p ? { ...p, text: e.target.value } : p))}
                />
              </div>
            </div>
            <div className="modal-foot">
              <button type="button" className="btn" onClick={() => setPreview(null)}>取消</button>
              <button type="button" className="btn" disabled={busy} onClick={() => void generate(true)}>
                {busy ? "生成中…" : "重新生成"}
              </button>
              <button
                type="button"
                className="btn primary"
                disabled={busy || !preview.text.trim()}
                onClick={() => {
                  onApply(preview.text.trim());
                  setPreview(null);
                  onToast("已替换为优化后的内容");
                }}
              >
                替换原文
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
