"""外部知识库检索服务：适配 RAGFlow / Dify / FastGPT / QAnything / 自定义 HTTP 检索接口。

统一输出片段：{"content": str, "score": float | None, "title": str | None}。
"""

import json
import logging
import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .crypto import decrypt_secret
from .errors import ApiError
from .models import KnowledgeConnector, KnowledgeRetrieval

logger = logging.getLogger("allroad")


def _to_float(val: Any) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return None


def normalize_chunks(raw: Any) -> list[dict[str, Any]]:
    """从多种外部知识库返回结构中提取片段列表。"""
    if raw is None:
        return []
    if isinstance(raw, str):
        return [{"content": raw, "score": None, "title": None}] if raw.strip() else []
    if isinstance(raw, list):
        out: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, str):
                if item.strip():
                    out.append({"content": item.strip(), "score": None, "title": None})
                continue
            if not isinstance(item, dict):
                continue
            # Dify 包装结构：{"segment": {"content": ...}, "score": ...}
            raw_seg = item.get("segment")
            seg: dict[str, Any] = raw_seg if isinstance(raw_seg, dict) else {}
            raw_doc = seg.get("document")
            doc: dict[str, Any] = raw_doc if isinstance(raw_doc, dict) else {}
            content = (
                item.get("content")
                or item.get("content_ltks")
                or item.get("text")
                or item.get("page_content")
                or item.get("q")
                or item.get("chunk")
                or seg.get("content")
            )
            if not isinstance(content, str) or not content.strip():
                continue
            score = (
                _to_float(item.get("score"))
                or _to_float(item.get("similarity"))
                or _to_float(item.get("vector_score"))
            )
            title = (
                item.get("title")
                or item.get("document_name")
                or item.get("document_keyword")
                or item.get("sourceName")
                or item.get("source")
                or doc.get("name")
            )
            out.append(
                {
                    "content": content.strip(),
                    "score": score,
                    "title": str(title)[:200] if title else None,
                }
            )
        return out
    if isinstance(raw, dict):
        # 常见嵌套：data.chunks / data.list / data.results / data.records
        data = raw.get("data")
        if isinstance(data, dict):
            for key in ("chunks", "list", "results", "records", "items"):
                if key in data:
                    return normalize_chunks(data[key])
        elif isinstance(data, list):
            return normalize_chunks(data)
        for key in ("chunks", "results", "records", "items", "list", "documents"):
            if key in raw and isinstance(raw[key], list):
                return normalize_chunks(raw[key])
    return []


def build_request_payload(
    connector_type: str,
    endpoint: str,
    config: dict[str, Any],
    query: str,
    top_k: int,
) -> tuple[str, dict[str, Any]]:
    """按平台类型生成 (url, json_body)，配置缺失抛 ApiError(KB_NOT_CONFIGURED)。"""
    ep = endpoint.rstrip("/")
    raw_extra = config.get("extra_body")
    extra_body: dict[str, Any] = raw_extra if isinstance(raw_extra, dict) else {}

    if connector_type == "ragflow":
        url = ep if ep.endswith("/api/v1/retrieval") else ep + "/api/v1/retrieval"
        ds_ids = config.get("dataset_ids")
        if not ds_ids and config.get("dataset_id"):
            ds_ids = [config["dataset_id"]]
        if not ds_ids:
            raise ApiError("KB_NOT_CONFIGURED", 400, "RAGFlow 需要在配置中填写 dataset_ids 或 dataset_id")
        body: dict[str, Any] = {"question": query, "dataset_ids": ds_ids, "top_k": top_k, **extra_body}
        return url, body

    if connector_type == "dify":
        if ep.endswith("/retrieve"):
            url = ep
        else:
            ds_id = config.get("dataset_id")
            if not ds_id:
                raise ApiError("KB_NOT_CONFIGURED", 400, "Dify 需要在配置中填写 dataset_id 或提供完整的 /retrieve 地址")
            url = f"{ep}/datasets/{ds_id}/retrieve"
        body = {
            "query": query,
            "retrieval_model": {
                "search_method": config.get("search_method", "hybrid_search"),
                "reranking_enable": False,
                "top_k": top_k,
                "score_threshold_enabled": False,
            },
            **extra_body,
        }
        return url, body

    if connector_type == "fastgpt":
        url = ep if ep.endswith("/searchTest") else ep + "/api/core/dataset/searchTest"
        ds_id = config.get("dataset_id")
        if not ds_id:
            raise ApiError("KB_NOT_CONFIGURED", 400, "FastGPT 需要在配置中填写 dataset_id")
        body = {"datasetId": ds_id, "text": query, "limit": top_k, **extra_body}
        return url, body

    # custom / qanything：使用通用 POST {query, top_k}
    url = ep
    body = {"query": query, "top_k": top_k, **extra_body}
    return url, body


async def query_external(
    *,
    connector_type: str,
    endpoint: str,
    api_key: str | None,
    config: dict[str, Any] | None,
    query: str,
    top_k: int,
    timeout: float = 15.0,
) -> list[dict[str, Any]]:
    url, payload = build_request_payload(connector_type, endpoint, config or {}, query, top_k)
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException as exc:
        raise ApiError("KB_UPSTREAM_ERROR", 502, "知识库检索超时（15 秒），请检查网络或端点") from exc
    except httpx.HTTPError as exc:
        raise ApiError("KB_UPSTREAM_ERROR", 502, f"无法连接知识库服务：{type(exc).__name__}") from exc

    if resp.status_code >= 400:
        snippet = resp.text[:200].replace("\n", " ")
        raise ApiError("KB_UPSTREAM_ERROR", 502, f"知识库服务返回 {resp.status_code}：{snippet}")
    try:
        raw = resp.json()
    except json.JSONDecodeError as exc:
        raise ApiError("KB_UPSTREAM_ERROR", 502, "知识库服务返回的内容不是有效 JSON") from exc

    # Dify 错误有时以非 0 code 返回
    if isinstance(raw, dict) and raw.get("code") not in (None, 0, 200, "0", "200") and not any(
        k in raw for k in ("data", "records", "chunks", "results")
    ):
        msg = str(raw.get("message") or raw.get("msg") or "")[:150]
        raise ApiError("KB_UPSTREAM_ERROR", 502, f"知识库服务返回错误码 {raw.get('code')}：{msg}")

    return normalize_chunks(raw)


async def retrieve_from_connector(
    db: AsyncSession,
    connector: KnowledgeConnector,
    *,
    user_id: uuid.UUID,
    query: str,
    top_k: int = 5,
    log_history: bool = True,
) -> list[dict[str, Any]]:
    if not connector.enabled:
        raise ApiError("KB_CONNECTOR_DISABLED", 400, f"知识库连接器「{connector.name}」已停用")
    api_key = decrypt_secret(connector.credentials_enc) if connector.credentials_enc else None
    chunks = await query_external(
        connector_type=str(connector.type),
        endpoint=connector.endpoint,
        api_key=api_key,
        config=connector.config or {},
        query=query,
        top_k=top_k,
    )
    if log_history:
        db.add(
            KnowledgeRetrieval(
                user_id=user_id,
                connector_id=connector.id,
                query=query[:2000],
                top_k=top_k,
                result_meta={
                    "count": len(chunks),
                    "titles": [c["title"] for c in chunks[:5] if c.get("title")],
                },
            )
        )
        await db.commit()
    return chunks


async def build_kb_context(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    connector_ids: list[uuid.UUID],
    query: str,
    per_connector: int = 3,
    max_chars: int = 4000,
) -> tuple[str, dict[str, Any]]:
    """为智能体对话组装知识库参考上下文；单个连接器失败只记日志不阻断回复。"""
    if not connector_ids:
        return "", {}
    rows = list(
        await db.scalars(
            select(KnowledgeConnector).where(
                KnowledgeConnector.id.in_(list(connector_ids)),
                KnowledgeConnector.owner_user_id == user_id,
                KnowledgeConnector.enabled.is_(True),
            )
        )
    )
    by_id = {str(r.id): r for r in rows}
    ordered = [by_id[str(cid)] for cid in connector_ids if str(cid) in by_id]
    if not ordered:
        return "", {}

    collected: list[tuple[str, dict[str, Any]]] = []
    used_names: list[str] = []
    failed_names: list[str] = []
    for conn in ordered[:5]:
        try:
            chunks = await retrieve_from_connector(
                db, conn, user_id=user_id, query=query, top_k=min(per_connector, 5), log_history=False
            )
            if chunks:
                used_names.append(conn.name)
                for ch in chunks[:per_connector]:
                    collected.append((conn.name, ch))
        except ApiError as exc:
            failed_names.append(conn.name)
            logger.warning("kb retrieval failed for connector=%s: %s", conn.name, exc.message)

    lines: list[str] = []
    total_len = 0
    for idx, (cname, ch) in enumerate(collected, 1):
        snippet = ch["content"][:800]
        title = f"（{ch['title']}）" if ch.get("title") else ""
        entry = f"[{idx}] 来源：{cname}{title}\n{snippet}\n"
        if total_len + len(entry) > max_chars:
            break
        lines.append(entry)
        total_len += len(entry)

    if not lines:
        meta = {"chunks": 0, "failed": failed_names} if failed_names else {}
        return "", meta

    block = (
        "\n\n【知识库参考资料】（以下来自外部知识库检索结果，回答时请优先参考；"
        "若资料与问题无关可忽略，不要编造资料中没有的内容）\n" + "".join(lines)
    )
    return block, {"chunks": len(lines), "connectors": used_names, "failed": failed_names}
