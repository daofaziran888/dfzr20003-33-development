"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

图录缺证办理有独立前缀 /api/catalogue，必须排在通用 /api/{module} 之前，
否则 /api/catalogue 会被当成未知模块。
"""
from __future__ import annotations

from app.routers import catalogue, cross_module, resource

# Register fixed /api/cross and /api/catalogue paths before /api/{module}/{entry_id}.
ROUTERS = [cross_module, catalogue, resource]
