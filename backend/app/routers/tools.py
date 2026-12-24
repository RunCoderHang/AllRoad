"""内置工具清单：供前端智能体编辑页勾选工具白名单。"""

from fastapi import APIRouter, Depends

from ..agent.tools import list_builtin_tools
from ..deps import get_current_user
from ..models import User
from ..schemas import ToolInfoOut

router = APIRouter(prefix="/v1", tags=["Tools"])


@router.get("/tools", response_model=list[ToolInfoOut])
async def get_tools(user: User = Depends(get_current_user)) -> list[ToolInfoOut]:
    return [
        ToolInfoOut(name=t.name, description=t.description, parameters=t.parameters)
        for t in list_builtin_tools()
    ]
