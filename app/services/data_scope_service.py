from dataclasses import dataclass, field
from typing import Any, Optional

from beanie import PydanticObjectId

from app.core.data_scope import (
    DATA_SCOPE_PROJECT,
    DATA_SCOPE_SELF,
    DATA_SCOPE_SUPERVISED,
    DATA_SCOPE_TEAM,
    DATA_SCOPE_TENANT,
    get_default_data_scope_weight,
    normalize_data_scope,
)
from app.core.logging_config import logger
from app.models.project import Project
from app.models.role import Role
from app.models.task import Task
from app.models.team import Team
from app.models.user import User


@dataclass
class ScopeContext:
    """当前用户已解析出的数据权限上下文，供后续构造过滤条件复用。"""

    tenant_id: Optional[PydanticObjectId]
    user_id: Optional[PydanticObjectId]
    user_email: Optional[str]
    effective_data_scopes: list[str] = field(default_factory=list)
    team_member_emails: list[str] = field(default_factory=list)
    team_member_user_ids: list[PydanticObjectId] = field(default_factory=list)
    supervised_task_ids: list[PydanticObjectId] = field(default_factory=list)
    supervised_out_task_ids: list[str] = field(default_factory=list)
    supervised_project_ids: list[PydanticObjectId] = field(default_factory=list)
    project_ids: list[PydanticObjectId] = field(default_factory=list)
    project_task_ids: list[PydanticObjectId] = field(default_factory=list)
    project_out_task_ids: list[str] = field(default_factory=list)
    is_superuser: bool = False

class DataScopeService:
    # 定义不同资源类型在不同 scope 下应该使用哪些字段做权限过滤。
    RESOURCE_SCOPE_FIELD_MAP: dict[str, dict[str, dict[str, Any]]] = {
        "data": {
            DATA_SCOPE_SELF: {"user_field": "user"},
            DATA_SCOPE_TEAM: {"user_field": "user"},
            DATA_SCOPE_SUPERVISED: {
                "task_fields": ["task_id", "out_task_id"],
                "task_id_source": DATA_SCOPE_SUPERVISED,
            },
            DATA_SCOPE_PROJECT: {"project_field": "project_id"},
        },
        "task": {
            DATA_SCOPE_SUPERVISED: {
                "task_fields": ["_id", "out_task_id"],
                "task_id_source": DATA_SCOPE_SUPERVISED,
            },
            DATA_SCOPE_PROJECT: {"project_field": "project_id"},
        },
        "project": {
            DATA_SCOPE_SUPERVISED: {
                "project_field": "_id",
                "project_id_source": DATA_SCOPE_SUPERVISED,
            },
            DATA_SCOPE_PROJECT: {"project_field": "_id"},
        },
        "subtask": {
            DATA_SCOPE_SELF: {"user_field": "user"},
            DATA_SCOPE_TEAM: {"user_field": "user"},
            DATA_SCOPE_SUPERVISED: {
                "task_fields": ["task_id"],
                "task_id_source": DATA_SCOPE_SUPERVISED,
            },
            DATA_SCOPE_PROJECT: {
                "task_fields": ["task_id"],
                "task_id_source": DATA_SCOPE_PROJECT,
            },
        },
    }

    @staticmethod
    def empty_filter() -> dict[str, Any]:
        """返回一个必定查不到数据的空过滤条件。"""
        return {"_id": {"$in": []}}

    @staticmethod
    def and_filters(*filters: Optional[dict[str, Any]]) -> dict[str, Any]:
        """合并多个过滤条件，并尽量拍平嵌套的 $and。"""
        parts: list[dict[str, Any]] = []
        for filter_item in filters:
            if not filter_item:
                continue
            if "$and" in filter_item and len(filter_item) == 1:
                parts.extend(
                    child for child in filter_item["$and"] if isinstance(child, dict)
                )
            else:
                parts.append(filter_item)
        if not parts:
            return {}
        if len(parts) == 1:
            return parts[0]
        return {"$and": parts}

    @staticmethod
    async def resolve_effective_data_scopes(current_user: Optional[User]) -> list[str]:
        """根据用户角色解析最终生效的数据权限范围。 先得到用户有哪些scope"""
        if not current_user:
            return [DATA_SCOPE_SELF]
        if getattr(current_user, "is_superuser", False):
            return [DATA_SCOPE_TENANT]

        role_codes = list(dict.fromkeys(getattr(current_user, "roles", []) or []))
        if not role_codes:
            return [DATA_SCOPE_SELF]

        roles = await Role.find({"code": {"$in": role_codes}}).to_list()
        role_map = {role.code: role for role in roles}
        scopes: set[str] = set()

        for role_code in role_codes:
            role = role_map.get(role_code)
            scopes.add(normalize_data_scope(getattr(role, "data_scope", None)))

        if DATA_SCOPE_TENANT in scopes:
            return [DATA_SCOPE_TENANT]

        if not scopes:
            return [DATA_SCOPE_SELF]

        return sorted(scopes, key=get_default_data_scope_weight)

    @staticmethod
    async def user_has_scope(current_user: Optional[User], target_scope: str) -> bool:
        """判断当前用户是否具备目标数据权限范围。"""
        if not current_user:
            return False
        if getattr(current_user, "is_superuser", False):
            return target_scope == DATA_SCOPE_TENANT
        return target_scope in await DataScopeService.resolve_effective_data_scopes(
            current_user
        )

    @staticmethod
    async def resolve_max_data_scope_weight(current_user: Optional[User]) -> int:
        if not current_user:
            return get_default_data_scope_weight(DATA_SCOPE_SELF)
        if getattr(current_user, "is_superuser", False):
            return get_default_data_scope_weight(DATA_SCOPE_TENANT)

        role_codes = list(dict.fromkeys(getattr(current_user, "roles", []) or []))
        if not role_codes:
            return get_default_data_scope_weight(DATA_SCOPE_SELF)

        roles = await Role.find({"code": {"$in": role_codes}}).to_list()
        if not roles:
            return get_default_data_scope_weight(DATA_SCOPE_SELF)

        weights: list[int] = []
        for role in roles:
            weight = getattr(role, "data_scope_weight", None)
            if weight is None:
                weight = get_default_data_scope_weight(getattr(role, "data_scope", None))
            weights.append(weight)
        return max(weights)

    @staticmethod
    async def build_scope_context(
        current_user: Optional[User],
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> ScopeContext:
        """预先计算后续拼接权限过滤器所需的邮箱、项目和任务信息。准备scope对应的项目ID-任务ID-团队成员信息"""
        if not current_user:
            return ScopeContext(
                tenant_id=tenant_id,
                user_id=None,
                user_email=None,
                effective_data_scopes=[DATA_SCOPE_SELF],
            )

        user_tenant_id = getattr(current_user, "tenant_id", None)
        scope_tenant_id = user_tenant_id if user_tenant_id is not None else tenant_id
        context = ScopeContext(
            tenant_id=scope_tenant_id,
            user_id=getattr(current_user, "id", None),
            user_email=getattr(current_user, "email", None),
            is_superuser=bool(getattr(current_user, "is_superuser", False)),
        )

        if context.is_superuser:
            context.effective_data_scopes = [DATA_SCOPE_TENANT]
            return context

        context.effective_data_scopes = await DataScopeService.resolve_effective_data_scopes(
            current_user
        )
        if DATA_SCOPE_TENANT in context.effective_data_scopes:
            return context

        # team 权限需要先展开当前用户带领团队下的所有成员邮箱。
        if DATA_SCOPE_TEAM in context.effective_data_scopes and context.user_email:
            team_match = {"group_leader_email": context.user_email}
            if context.tenant_id is not None:
                team_match["tenant_id"] = context.tenant_id
            teams = await Team.find(
                team_match
            ).to_list()
            team_ids = [team.id for team in teams]
            if team_ids:
                member_match = {"team_id": {"$in": team_ids}}
                if context.tenant_id is not None:
                    member_match["tenant_id"] = context.tenant_id
                members = await User.get_motor_collection().find(
                    member_match,
                    {"_id": 1, "email": 1},
                ).to_list(length=None)
                context.team_member_emails = list(
                    dict.fromkeys(
                        item.get("email")
                        for item in members
                        if item.get("email")
                    )
                )
                context.team_member_user_ids = list(
                    dict.fromkeys(
                        item.get("_id")
                        for item in members
                        if item.get("_id")
                    )
                )

        # supervised 权限依赖当前用户所监管的任务ID与外部任务ID
        if DATA_SCOPE_SUPERVISED in context.effective_data_scopes and context.user_email:
            supervised_match = {
                "status": {"$ne": "DELETE"},
                "assigned_supervisor_emails": context.user_email,
            }
            if context.tenant_id is not None:
                supervised_match["tenant_id"] = context.tenant_id
            supervised_docs = await Task.aggregate(
                [
                    {"$match": supervised_match},
                    {"$project": {"_id": 1, "out_task_id": 1, "project_id": 1}},
                ]
            ).to_list()
            context.supervised_task_ids = [
                item["_id"] for item in supervised_docs if item.get("_id")
            ]
            context.supervised_out_task_ids = list(
                dict.fromkeys(
                    item.get("out_task_id")
                    for item in supervised_docs
                    if item.get("out_task_id")
                )
            )
            context.supervised_project_ids = list(
                dict.fromkeys(
                    item.get("project_id")
                    for item in supervised_docs
                    if item.get("project_id")
                )
            )

        # project 权限依赖当前用户负责的项目，以及这些项目下的任务。
        if DATA_SCOPE_PROJECT in context.effective_data_scopes and context.user_email:
            project_match = {
                "status": {"$ne": "DELETE"},
                "$or": [
                    {"production_owner": context.user_email},
                    {"delivery_owner": context.user_email},
                ],
            }
            if context.tenant_id is not None:
                project_match["tenant_id"] = context.tenant_id
            project_docs = await Project.aggregate(
                [
                    {"$match": project_match},
                    {"$project": {"_id": 1}},
                ]
            ).to_list()
            context.project_ids = [
                item["_id"] for item in project_docs if item.get("_id")
            ]
            if context.project_ids:
                project_task_match = {
                    "status": {"$ne": "DELETE"},
                    "project_id": {"$in": context.project_ids},
                }
                if context.tenant_id is not None:
                    project_task_match["tenant_id"] = context.tenant_id
                project_task_docs = await Task.aggregate(
                    [
                        {"$match": project_task_match},
                        {"$project": {"_id": 1, "out_task_id": 1}},
                    ]
                ).to_list()
                context.project_task_ids = [
                    item["_id"] for item in project_task_docs if item.get("_id")
                ]
                context.project_out_task_ids = list(
                    dict.fromkeys(
                        item.get("out_task_id")
                        for item in project_task_docs
                        if item.get("out_task_id")
                    )
                )

        return context

    @staticmethod
    def _resolve_task_values(
        task_id_source: str,
        context: ScopeContext,
    ) -> tuple[list[PydanticObjectId], list[str]]:
        """根据任务来源选择要用于过滤的任务标识集合。"""
        if task_id_source == DATA_SCOPE_PROJECT:
            return context.project_task_ids, []
        return context.supervised_task_ids, context.supervised_out_task_ids

    @staticmethod
    def _resolve_project_values(
        project_id_source: str,
        context: ScopeContext,
    ) -> list[PydanticObjectId]:
        if project_id_source == DATA_SCOPE_SUPERVISED:
            return context.supervised_project_ids
        return context.project_ids

    @staticmethod
    def _build_scope_clause(
        scope_name: str,
        scope_config: dict[str, Any],
        context: ScopeContext,
    ) -> Optional[dict[str, Any]]:
        """把单个 scope 转成当前资源类型对应的一段 Mongo 过滤条件。"""
        user_field = scope_config.get("user_field")
        if user_field:
            if scope_name == DATA_SCOPE_SELF and context.user_email:
                return {user_field: context.user_email}
            if scope_name == DATA_SCOPE_TEAM and context.team_member_emails:
                return {user_field: {"$in": context.team_member_emails}}
            return None

        project_field = scope_config.get("project_field")
        if project_field:
            project_ids = DataScopeService._resolve_project_values(
                scope_config.get("project_id_source", scope_name),
                context,
            )
            if not project_ids:
                return None
            return {project_field: {"$in": project_ids}}

        task_fields = scope_config.get("task_fields") or []
        if task_fields:
            task_ids, out_task_ids = DataScopeService._resolve_task_values(
                scope_config.get("task_id_source", scope_name),
                context,
            )
            task_clauses: list[dict[str, Any]] = []
            for field_name in task_fields:
                if field_name in {"_id", "task_id"} and task_ids:
                    task_clauses.append({field_name: {"$in": task_ids}})
                elif field_name == "out_task_id" and out_task_ids:
                    task_clauses.append({field_name: {"$in": out_task_ids}})
            if not task_clauses:
                return None
            if len(task_clauses) == 1:
                return task_clauses[0]
            return {"$or": task_clauses}
        return None

    @staticmethod
    def build_resource_scope_filter_from_context(
        resource_type: str,
        context: ScopeContext,
    ) -> dict[str, Any]:
        """基于已计算好的 ScopeContext 生成最终资源过滤条件。根据 resource_type 取出该资源的映射配置"""
        if context.is_superuser:
            return {}

        resource_scope_config = DataScopeService.RESOURCE_SCOPE_FIELD_MAP.get(
            resource_type
        )
        if resource_scope_config is None:
            raise ValueError(f"不支持的资源类型: {resource_type}")

        if DATA_SCOPE_TENANT in context.effective_data_scopes:
            if context.tenant_id is None:
                return DataScopeService.empty_filter()
            return {"tenant_id": context.tenant_id}

        scope_clauses: list[dict[str, Any]] = []
        for scope_name in context.effective_data_scopes:
            scope_config = resource_scope_config.get(scope_name)
            if not scope_config:
                continue
            scope_clause = DataScopeService._build_scope_clause(
                scope_name,
                scope_config,
                context,
            )
            if scope_clause:
                scope_clauses.append(scope_clause)

        if not scope_clauses:
            base_filter = DataScopeService.empty_filter()
        elif len(scope_clauses) == 1:
            base_filter = scope_clauses[0]
        else:
            # 多个 scope 同时生效时，只要命中其中一个权限范围即可访问。
            base_filter = {"$or": scope_clauses}

        if context.tenant_id is None:
            return base_filter
        return DataScopeService.and_filters({"tenant_id": context.tenant_id}, base_filter)

    @staticmethod
    async def build_resource_scope_filter(
        resource_type: str,
        current_user: Optional[User],
    ) -> dict[str, Any]:
        """对外入口：直接根据当前用户生成资源权限过滤条件。"""
        context = await DataScopeService.build_scope_context(current_user)
        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            resource_type,
            context,
        )
        logger.info(
            "数据范围解析完成 请求资源类型={} 有效数据范围={}",
            resource_type,
            context.effective_data_scopes,
        )
        return scope_filter

    @staticmethod
    async def build_compatible_resource_scope_filter(
        resource_type: str,
        current_user: Optional[User],
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> dict[str, Any]:
        """兼容无组织用户传入目标组织后再按自身角色范围计算过滤条件。"""
        context = await DataScopeService.build_scope_context(current_user, tenant_id)
        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            resource_type,
            context,
        )
        logger.info(
            "数据范围解析完成 请求资源类型={} 有效数据范围={}",
            resource_type,
            context.effective_data_scopes,
        )
        return scope_filter

    @staticmethod
    def is_tenant_only_scope_filter(
        scope_filter: Optional[dict[str, Any]],
        tenant_id: Optional[PydanticObjectId],
    ) -> bool:
        """判断过滤条件是否仅按 tenant_id 约束，没有额外权限限制。"""
        if not scope_filter:
            return True
        if tenant_id is None:
            return False
        return scope_filter == {"tenant_id": tenant_id}
