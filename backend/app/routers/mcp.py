"""MCP 外部工具服务管理：CRUD 与连通性/工具清单测试。"""

import datetime
import json
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.mcp_client import (
    McpError,
    clear_server_cache,
    get_server_tools,
    server_to_config,
)
from ..crypto import encrypt_secret
from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import McpServer, User
from ..schemas import (
    McpServerCreate,
    McpServerOut,
    McpServerPatch,
    McpTestOut,
    McpTestToolOut,
)

router = APIRouter(prefix="/v1/mcp", tags=["MCP"])


def _dump_enc(value: dict[str, str] | None) -> str | None:
    if not value:
        return None
    cleaned = {str(k): str(v) for k, v in value.items() if str(k).strip()}
    if not cleaned:
        return None
    return encrypt_secret(json.dumps(cleaned, ensure_ascii=False))


def _to_out(row: McpServer) -> McpServerOut:
    return McpServerOut(
        id=row.id,
        name=row.name,
        transport=row.transport,  # type: ignore[arg-type]
        command=row.command,
        args=[str(a) for a in (row.args or [])],
        url=row.url,
        enabled=row.enabled,
        has_env=bool(row.env_enc),
        has_headers=bool(row.headers_enc),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def _get_owned(db: AsyncSession, user: User, server_id: uuid.UUID) -> McpServer:
    row = await db.scalar(
        select(McpServer).where(McpServer.id == server_id, McpServer.owner_user_id == user.id)
    )
    if row is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "MCP 服务不存在")
    return row


@router.get("/servers", response_model=list[McpServerOut])
async def list_servers(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[McpServerOut]:
    rows = list(
        await db.scalars(
            select(McpServer)
            .where(McpServer.owner_user_id == user.id)
            .order_by(McpServer.created_at.desc())
        )
    )
    return [_to_out(r) for r in rows]


@router.post("/servers", status_code=status.HTTP_201_CREATED, response_model=McpServerOut)
async def create_server(
    body: McpServerCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> McpServerOut:
    exists = await db.scalar(
        select(McpServer).where(McpServer.owner_user_id == user.id, McpServer.name == body.name)
    )
    if exists is not None:
        raise ApiError("CONFLICT", 409, f"同名 MCP 服务已存在：{body.name}")
    row = McpServer(
        owner_user_id=user.id,
        name=body.name,
        transport=body.transport,
        command=(body.command or "").strip() or None,
        args=[str(a) for a in body.args],
        env_enc=_dump_enc(body.env),
        url=(body.url or "").strip() or None,
        headers_enc=_dump_enc(body.headers),
        enabled=body.enabled,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _to_out(row)


@router.patch("/servers/{id}", response_model=McpServerOut)
async def patch_server(
    id: uuid.UUID,
    body: McpServerPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> McpServerOut:
    row = await _get_owned(db, user, id)
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        name = str(data["name"]).strip()
        if not name:
            raise ApiError("VALIDATION_ERROR", 422, "名称不能为空")
        dup = await db.scalar(
            select(McpServer).where(
                McpServer.owner_user_id == user.id, McpServer.name == name, McpServer.id != row.id
            )
        )
        if dup is not None:
            raise ApiError("CONFLICT", 409, f"同名 MCP 服务已存在：{name}")
        row.name = name
    for field in ("transport", "command", "url", "enabled"):
        if field in data and data[field] is not None:
            setattr(row, field, data[field])
    if "args" in data and data["args"] is not None:
        row.args = [str(a) for a in data["args"]]
    if "env" in data and data["env"] is not None:
        row.env_enc = _dump_enc(data["env"])
    if "headers" in data and data["headers"] is not None:
        row.headers_enc = _dump_enc(data["headers"])
    if row.transport == "stdio" and not (row.command or "").strip():
        raise ApiError("VALIDATION_ERROR", 422, "stdio 类型必须提供启动命令 command")
    if row.transport == "http" and not (row.url or "").strip():
        raise ApiError("VALIDATION_ERROR", 422, "http 类型必须提供 url")
    row.updated_at = datetime.datetime.now(datetime.UTC)
    await db.commit()
    await db.refresh(row)
    clear_server_cache(row.id)
    return _to_out(row)


@router.delete("/servers/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_server(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    row = await _get_owned(db, user, id)
    await db.delete(row)
    await db.commit()
    clear_server_cache(row.id)


@router.post("/servers/{id}/test", response_model=McpTestOut)
async def test_server(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> McpTestOut:
    row = await _get_owned(db, user, id)
    try:
        tools = await get_server_tools(server_to_config(row), use_cache=False, timeout=10.0)
    except McpError as exc:
        return McpTestOut(ok=False, error=str(exc))
    except Exception as exc:  # noqa: BLE001
        return McpTestOut(ok=False, error=f"连接失败：{type(exc).__name__}: {exc}")
    return McpTestOut(
        ok=True,
        tools=[McpTestToolOut(name=t["name"], description=t.get("description") or "") for t in tools],
    )
