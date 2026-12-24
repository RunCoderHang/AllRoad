"""工具清单：内置工具 + 已启用的 MCP 外部工具（供前端智能体编辑页勾选）。"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.mcp_client import get_server_tools, mcp_tool_full_name, server_to_config, slugify_server_name
from ..agent.tools import list_builtin_tools
from ..deps import get_current_user, get_db
from ..models import McpServer, User
from ..schemas import ToolInfoOut

router = APIRouter(prefix="/v1", tags=["Tools"])


@router.get("/tools", response_model=list[ToolInfoOut])
async def get_tools(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ToolInfoOut]:
    result = [
        ToolInfoOut(name=t.name, description=t.description, parameters=t.parameters)
        for t in list_builtin_tools()
    ]
    servers = list(
        await db.scalars(
            select(McpServer).where(McpServer.owner_user_id == user.id, McpServer.enabled.is_(True))
        )
    )
    for srv in servers:
        try:
            tools = await get_server_tools(server_to_config(srv), use_cache=True, timeout=8.0)
        except Exception:  # noqa: BLE001
            continue  # 不可用的 MCP 服务不影响其余工具展示
        slug = slugify_server_name(srv.name)
        for t in tools:
            result.append(
                ToolInfoOut(
                    name=mcp_tool_full_name(slug, t["name"]),
                    description=f"[MCP·{srv.name}] {t.get('description') or t['name']}",
                    parameters=t.get("inputSchema") or {"type": "object", "properties": {}},
                    source="mcp",
                    server_name=srv.name,
                )
            )
    return result
