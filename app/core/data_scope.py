from typing import Literal


DATA_SCOPE_SELF = "self"
DATA_SCOPE_TEAM = "team"
DATA_SCOPE_SUPERVISED = "supervised"
DATA_SCOPE_PROJECT = "project"
DATA_SCOPE_TENANT = "tenant"

DataScopeType = Literal[
    "self",
    "team",
    "supervised",
    "project",
    "tenant",
]

VALID_DATA_SCOPES: tuple[str, ...] = (
    DATA_SCOPE_SELF,
    DATA_SCOPE_TEAM,
    DATA_SCOPE_SUPERVISED,
    DATA_SCOPE_PROJECT,
    DATA_SCOPE_TENANT,
)

DATA_SCOPE_DEFAULT_WEIGHTS: dict[str, int] = {
    DATA_SCOPE_SELF: 10,
    DATA_SCOPE_TEAM: 20,
    DATA_SCOPE_SUPERVISED: 25,
    DATA_SCOPE_PROJECT: 30,
    DATA_SCOPE_TENANT: 40,
}

# 仅用于初始化 / 回填脚本，不可用于运行时权限推断。
ROLE_DATA_SCOPE_SEED_MAP: dict[str, str] = {
    "collector": DATA_SCOPE_SELF,
    "group_leader": DATA_SCOPE_TEAM,
    "team_leader": DATA_SCOPE_SUPERVISED,
    "supervisor": DATA_SCOPE_PROJECT,
    "delivery_supervisor": DATA_SCOPE_PROJECT,
    "manager": DATA_SCOPE_TENANT,
    "manager_read": DATA_SCOPE_TENANT,
}


def normalize_data_scope(scope: str | None) -> str:
    candidate = (scope or "").strip().lower()
    if candidate in VALID_DATA_SCOPES:
        return candidate
    return DATA_SCOPE_SELF


def get_default_data_scope_weight(scope: str | None) -> int:
    return DATA_SCOPE_DEFAULT_WEIGHTS[normalize_data_scope(scope)]


def get_seed_data_scope_for_role(role_code: str | None) -> str:
    candidate = (role_code or "").strip().lower()
    return ROLE_DATA_SCOPE_SEED_MAP.get(candidate, DATA_SCOPE_SELF)
