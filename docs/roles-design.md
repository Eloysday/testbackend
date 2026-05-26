# 多角色数据权限范围设计

## 1. 目标

本文用于统一多角色场景下的数据权限设计，解决以下问题：

- 当前代码仍存在按角色名硬编码判断数据范围的问题。
- 现有 `user_filter` 只能表达“本人 / 小组成员”这类单轴过滤，无法承接 `project`、`supervised` 等范围。
- 不同接口各自实现权限判断，容易造成列表、详情、导出、统计结果不一致。

设计目标：

- 数据范围由 `data_scope` 明确定义，不由角色名隐式推导。
- 多角色按并集组合，避免权限异常缩小。
- 仅 `tenant` 可短路，其他范围统一并集。
- 超级管理员直接绕过，不参与范围组合规则。
- 所有资源查询统一通过 `DataScopeService` 计算并下推到Mongo查询或聚合管道。

## 2. 核心规则

### 2.1 角色字段

`role` 表新增字段：

```python
data_scope: str
data_scope_weight: int
```

语义约束：

- `data_scope` 决定权限语义。
- `data_scope_weight` 仅用于短路顺序和内部排序，不参与最终授权判定。
- 单个角色只配置一个 `data_scope`。
- 用户的多个 `data_scope` 只能来自多个角色的聚合结果，不能直接写进单个角色字段。
- 禁止仅根据 `weight` 取单个最大角色作为最终权限来源。

### 2.2 data_scope 枚举

```text
self
仅本人数据。

team
小组范围数据。

supervised
按任务督导关系可见的数据。

project
按负责项目关系可见的数据。

tenant
当前组织全部数据。
```

推荐权重：

```text
self        = 10
team        = 20
supervised  = 25
project     = 30
tenant      = 40
```

### 2.3 用户有效范围

用户拥有多个角色时，先收集这些角色各自的 `data_scope`，再按以下规则计算最终有效范围：

1. `data_scope` 决定语义，`weight` 仅用于短路顺序，不参与最终授权判定。
2. 仅 `tenant` 可短路。
3. `self`、`team`、`supervised`、`project` 一律按并集组合。
4. 超级管理员不参与该规则，直接绕过。
5. 角色缺少 `data_scope` 配置时，默认按最小权限处理：`data_scope = self`。
6. 禁止因为角色名相似而在业务代码中做字符串推导映射。

示例：

```text
用户角色：supervisor + team_leader
用户有效 data_scope：project + supervised

supervisor      -> project
team_leader     -> supervised

最终可见范围 = project ∪ supervised
```

若用户任一角色命中 `tenant`：

```text
最终可见范围 = tenant
```

### 2.4 本人是否天然包含

`team`、`supervised`、`project` 是否天然包含本人，统一规定如下：

- 不做“天然包含本人”的额外兜底推断。
- 是否能看到本人数据，取决于对应范围查询结果是否自然命中本人。
- 如果业务要求“无论如何都能看到本人数据”，必须让该用户拥有一个 `data_scope = self` 的角色，或在用户有效范围中显式保留 `self`。

这样可以避免因为隐式补本人权限而放大可见范围。

## 3. 范围语义

### 3.1 self

仅查看本人数据。

示例：

```js
{
  user: current_user.email
}
```

### 3.2 team

查看当前用户负责小组的成员数据。

示例：

```js
{
  user: { $in: team_member_emails }
}
```

约束：

- `team` 表示组织结构上的小组范围。
- `team` 不等于 `supervised`。

### 3.3 supervised

查看当前用户作为督导员被指派到的任务相关数据。

示例：

```js
{
  $or: [
    { task_id: { $in: supervisedTaskIds } },
    { out_task_id: { $in: supervisedOutTaskIds } }
  ]
}
```

约束：

- `supervised` 是范围枚举，不是角色名。
- `supervisor` 角色不等于 `supervised` 范围。

### 3.4 project

查看当前用户负责项目的数据。

当前用户邮箱命中项目的以下任一字段即视为负责项目：

- `production_owner`
- `delivery_owner`

示例：

```js
{
  project_id: { $in: responsibleProjectIds }
}
```

约束：

- `project` 不按组织架构扩散。
- `project` 不按督导关系扩散。
- 仅按项目负责人关系过滤。

### 3.5 tenant

查看当前组织全部数据。

示例：

```js
{
  tenant_id: current_tenant_id
}
```

## 4. 角色映射示例

```text
collector:
data_scope = self
data_scope_weight = 10

group_leader:
data_scope = team
data_scope_weight = 20

team_leader:
data_scope = supervised
data_scope_weight = 25

supervisor:
data_scope = project
data_scope_weight = 30

delivery_supervisor:
data_scope = project
data_scope_weight = 30

manager:
data_scope = tenant
data_scope_weight = 40

manager_read:
data_scope = tenant
data_scope_weight = 40
```

说明：

- `collector`、`supervisor`、`team_leader` 才是角色编码。
- `self`、`team`、`supervised`、`project`、`tenant` 是数据范围枚举。
- 角色到范围是单向映射，禁止在代码中因名称相似做推断映射。

## 5. 实现规范

### 5.1 统一服务

所有数据范围计算统一收口到 `DataScopeService`，禁止控制器、DAL、业务 Service 各自实现角色判断。

统一服务至少负责：

- 解析用户全部角色的 `data_scope`
- 构建 `ScopeContext`
- 构建资源级 `scope_filter`
- 对 `tenant` 做短路
- 对 `self/team/supervised/project` 做并集组合

### 5.2 查询合并规则

业务条件与权限条件必须使用 `$and` 合并。

```python
query = {
    "$and": [
        business_filter,
        scope_filter,
    ]
}
```

禁止以下做法：

- 先按 `_id` 查记录，再在应用层判断是否有权限
- 先查出业务数据，再在代码里二次过滤
- 只拼 `user_filter`

### 5.3 资源映射层

统一策略层只负责计算“可见边界”，不直接假设所有资源都用同一组字段。

建议按资源类型定义映射：

```python
RESOURCE_SCOPE_FIELD_MAP = {
    "data": {
        "self": {"user_field": "user"},
        "team": {"user_field": "user"},
        "supervised": {"task_fields": ["task_id", "out_task_id"]},
        "project": {"project_field": "project_id"},
    },
    "task": {
        "supervised": {"task_fields": ["_id", "out_task_id"]},
        "project": {"project_field": "project_id"},
    },
    "project": {
        "project": {"project_field": "_id"},
    },
}
```

### 5.4 空范围处理

统一规定：

- `team_member_emails` 为空，则 `team` 子句为空。
- `supervised_task_ids` 和 `supervised_out_task_ids` 都为空，则 `supervised` 子句为空。
- `project_ids` 为空，则 `project` 子句为空。
- 某个范围为空时，不允许自动降级放大为 `self` 或 `tenant`。
- 所有范围子句都为空时，返回空结果过滤条件。

### 5.5 统计与批量接口

统计、导出、批量类接口查询必须下推到 Mongo聚合。

规则：

- 能在 `$match` 完成的，必须在 `$match` 完成。
- 涉及一跳或两跳关联的，使用 `$lookup + $match`。
- 禁止批量拉取大批 `_id` 到应用层再二次聚合。

## 6. 接口接入范围

以下接口必须优先统一接入 `DataScopeService`：

- 数据列表查询
- 数据详情查询
- 数据导出
- 数据预览
- 今日排期相关查询
- 历史排期相关查询
- 任务列表查询
- 任务列表中涉及数据统计的部分
- 首页统计接口
- 交付预览 / 交付数据查询

## 7. 当前代码落地要求

针对现有代码，明确要求如下：

### 7.1 禁止继续按角色名硬编码判断

当前问题：

- `app/core/dal.py` 仍按角色名判断 `manager`、`supervisor`、`team_leader`。

处理要求：

- 删除该类硬编码判断职责。
- `dal` 仅保留依赖注入和租户提取能力。
- 范围判断统一交给 `DataScopeService`。

### 7.2 禁止继续以 user_filter 作为主权限模型

当前问题：

- `app/api/v1/data.py`
- `app/services/data_service.py`

仍主要依赖 `user_filter`，无法承接 `project`、`supervised`。

处理要求：

- 所有 `data` 相关接口统一改为接收 `scope_filter`。
- 列表、详情、删除、导出、预览必须统一按资源范围过滤。

### 7.3 删除接口层 team_leader 特判

当前问题：

- `app/api/v1/task.py` 里直接将 `team_leader` 用户映射为 `assigned_supervisor_email=user.email`。

处理要求：

- 删除接口层特判。
- 任务资源权限统一改为 `DataScopeService.build_resource_scope_filter("task", ...)`。

## 8. 默认值与兼容策略

统一默认策略：

```text
角色缺少 data_scope 配置
=> 默认 data_scope = self
```

兼容建议：

- 先补齐已有角色的 `data_scope`
- 再逐步替换旧权限入口
- 在替换完成前，可允许统一服务对“缺失配置角色”做最小权限兜底

## 9. 索引建议

至少补齐以下索引：

```text
project:
{ tenant_id: 1, status: 1, production_owner: 1 }
{ tenant_id: 1, status: 1, delivery_owner: 1 }

task:
{ tenant_id: 1, status: 1, assigned_supervisor_emails: 1 }
{ tenant_id: 1, project_id: 1 }
{ tenant_id: 1, out_task_id: 1 }

业务资源集合:
{ tenant_id: 1, user: 1 }
{ tenant_id: 1, project_id: 1 }
{ tenant_id: 1, task_id: 1 }
{ tenant_id: 1, out_task_id: 1 }
```

## 10. 日志与排查

建议统一记录以下字段：

- `tenant_id`
- `user_id`
- `resource_type`
- `effective_data_scopes`
- `scope_filter`

便于排查“为什么这个用户能看 / 不能看这条数据”。

## 11. 可扩展方向

后续如需扩展更多范围，可继续增加新的 `data_scope` 枚举，例如：

```text
workstation
只看绑定工位的数据。

custom
自定义数据范围。
```

扩展原则：

- 新增范围必须定义明确过滤语义。
- 新增范围必须接入统一资源映射层。
- 不允许回退到按角色名硬编码判断。

## 12. 本次改造代码落地总结

以下内容总结本次最终保留在代码库中的改动，按文件说明“采用的方法 / 改动前 / 改动后”。

### 12.1 核心定义与统一服务

- `app/core/data_scope.py`
  改动方法：新增统一枚举常量、默认权重表、归一化函数、初始化角色默认范围映射。
  改动前：系统内没有独立的 `data_scope` 核心定义，范围语义散落在各处，角色范围缺少统一常量约束。
  改动后：新增 `self/team/supervised/project/tenant` 常量、`normalize_data_scope`、`get_default_data_scope_weight`、`get_seed_data_scope_for_role`，为模型、服务、初始化脚本提供统一基础能力。

- `app/services/data_scope_service.py`
  改动方法：新增统一权限服务，使用 `ScopeContext + 资源映射 + Mongo 过滤条件拼装` 的方式收口全部数据范围计算。
  改动前：不同接口、不同 Service 各自实现权限判断，且只能较弱地表达“本人/部分人员”这类过滤。
  改动后：统一提供用户有效范围解析、`tenant` 短路、`self/team/supervised/project` 并集、资源级 `scope_filter` 构建、空范围返回空结果过滤、tenant-only 缓存判定等能力；接口层和业务层都通过该服务获取权限过滤条件。

- `app/core/dal.py`
  改动方法：移除旧的角色名硬编码辅助函数，改为注入统一 `scope_filter` 依赖。
  改动前：`dal` 层内含基于角色名的权限推断和 `user_filter` 生成逻辑。
  改动后：`dal` 层只保留租户提取和 `get_scope_filter(resource_type)` 依赖注入，数据范围判断统一下沉到 `DataScopeService`。

### 12.2 角色模型与角色服务

- `app/models/role.py`
  改动方法：扩展角色模型字段。
  改动前：角色仅包含 `code/name/description/permissions`，没有显式数据范围定义。
  改动后：新增 `data_scope` 与 `data_scope_weight`，单个角色显式声明自身数据范围及默认权重。

- `app/schemas/role_schema.py`
  改动方法：同步扩展角色输入输出 Schema。
  改动前：角色创建、更新、返回结构里不包含数据范围字段。
  改动后：`RoleBase/RoleUpdate/RoleRead` 均支持 `data_scope/data_scope_weight`，并保留中文说明字段。

- `app/services/role_service.py`
  改动方法：在角色创建与更新时增加范围字段归一化和默认权重同步。
  改动前：角色服务仅处理原有角色字段；如果后续补上范围字段，也没有统一兜底和权重同步逻辑。
  改动后：新增 `_normalize_role_scope_payload`；创建角色时自动补全默认范围和权重；更新角色时如果只改 `data_scope` 未显式传 `data_scope_weight`，会自动切换到该范围对应的默认权重，避免旧权重残留。

### 12.3 数据接口与数据服务

- `app/api/v1/data.py`
  改动方法：接口依赖从 `user_filter` 改为 `scope_filter`。
  改动前：列表、导出、详情、预览、删除等接口只接 `user_filter`，无法表达 `project`、`supervised` 等复杂范围。
  改动后：统一 `Depends(get_scope_filter("data"))`，把资源级权限过滤条件传入 `DataService`。

- `app/services/data_service.py`
  改动方法：以 `_merge_scope_filter` 合并业务条件和权限条件，并把详情/预览权限校验下推到 Mongo 查询。
  改动前：主要以 `user_filter` 过滤 `user` 字段；详情/预览存在“先查记录，再在应用层判断权限”的模式。
  改动后：所有涉及权限的查询都接受 `scope_filter`；列表、导出、删除、详情、预览统一通过 `DataScopeService.and_filters(...)` 组合查询条件；详情/预览直接使用 `_id + scope_filter` 查询，避免应用层二次判权。

### 12.4 任务接口与任务服务

- `app/api/v1/task.py`
  改动方法：删除接口层对 `team_leader` 的权限特判，统一接入 `scope_filter`。
  改动前：接口层会把 `team_leader` 用户特殊映射成 `assigned_supervisor_email=user.email`，权限模型依赖角色名。
  改动后：统一通过 `Depends(get_scope_filter("task"))` 传入任务资源范围；任务列表、任务筛选、任务详情都不再在接口层硬编码角色判断。

- `app/services/task_service.py`
  改动方法：任务详情和任务列表统一拼接范围过滤条件。
  改动前：`get_task` 直接按 `_id` 取任务；任务列表内部依赖接口层传入的特化条件，权限逻辑不统一。
  改动后：`get_task` 改为 `_id + scope_filter` 查询；`list_tasks` 支持 `scope_filter` 并在 Mongo `match_conditions` 内合并权限范围，实现同一权限模型下的列表和详情一致性。

### 12.5 排期接口与排期服务

- `app/api/v1/sub_task.py`
  改动方法：排期接口统一改为 `scope_filter` 模型，并在筛选接口内使用 `DataScopeService.and_filters`。
  改动前：排期列表、筛选、导出主要依赖 `user_filter`，权限只能表达为某个 `user`。
  改动后：排期列表、筛选、导出统一接入 `Depends(get_scope_filter("subtask"))`；筛选接口按统一方式组合业务过滤与权限过滤。

- `app/services/sub_task_service.py`
  改动方法：列表、轻量列表、导出统一接受 `scope_filter`。
  改动前：通过 `user_filter` 直接限定 `user` 字段，无法覆盖 `project/supervised` 类型范围。
  改动后：统一通过 `DataScopeService.and_filters(...)` 合并权限条件；导出内部也复用统一权限过滤结果。

### 12.6 统计接口与统计服务

- `app/api/v1/statistics.py`
  改动方法：统计接口按资源类型注入 `scope_filter`，并在非 tenant-only 范围下禁用首页缓存。
  改动前：统计接口主要依赖 `user_filter` 或默认全局缓存；缓存未区分是否为组织全量范围。
  改动后：`overview/daily_total/today_avg_duration/project_total_counts/task_upload_summary` 使用 `data` 资源范围，`progress_by_date` 使用 `subtask` 资源范围；只有 `scope_filter == {"tenant_id": tenant_id}` 时才使用首页缓存，避免跨权限污染。

- `app/services/statistics_service.py`
  改动方法：新增 `_merge_scope_filter`，将权限过滤统一下推到 Mongo 聚合；修正 `progress_by_date` 为纯聚合管道。
  改动前：多个统计接口没有统一接入资源级数据范围；`progress_by_date` 存在先取 `SubTask` 列表再拉回应用层统计通过数的逻辑，不满足“统计接口下推数据库”的要求。
  改动后：所有统计方法都支持 `scope_filter` 并在 `$match` 阶段合并；`progress_by_date` 改为 `SubTask -> Task -> Data` 的聚合链路，在数据库内完成目标数与通过数计算。

### 12.7 团队接口

- `app/api/v1/team.py`
  改动方法：把旧的全局权限判断改为 `DataScopeService.user_has_scope(..., tenant)`。
  改动前：团队接口通过旧辅助函数判断是否具有全局数据权限。
  改动后：统一根据用户有效 `data_scope` 判断是否命中 `tenant` 范围，从而决定是否允许按督导员维度限制团队数据。

### 12.8 项目接口与项目服务

- `app/api/v1/project.py`
  改动方法：项目列表、详情、快速筛选、修改、删除、关闭、重开统一接入 `scope_filter`。
  改动前：项目接口仅按 `tenant_id` 做组织隔离，详情与变更类接口没有接入资源级范围过滤。
  改动后：统一通过 `Depends(get_scope_filter("project"))` 注入项目资源范围，避免接口层绕过 `data_scope` 直接访问或修改非可见项目。

- `app/services/project_service.py`
  改动方法：新增项目服务层统一的 `scope_filter` 合并与 `_id + scope_filter` 查询入口。
  改动前：`get_project/update_project/delete_project/close_project/reopen_project` 直接按 `Project.get(project_id)` 取项目；`list_projects` 只按 `tenant_id + kw + status` 查询。
  改动后：项目详情和所有变更类操作统一改为 `业务条件 + scope_filter` 查询；项目列表也按 `DataScopeService.and_filters(...)` 合并权限条件，确保 `project/tenant` 范围在项目资源上真正生效。

### 12.9 索引补强

- `app/models/project.py`
  改动方法：补充项目范围查询索引。
  改动前：按 `production_owner/delivery_owner` 查项目负责范围时缺少针对性索引。
  改动后：新增 `tenant_id + status + production_owner`、`tenant_id + status + delivery_owner` 相关索引，支撑 `project` 范围解析。

- `app/models/task.py`
  改动方法：补充任务范围与统计查询索引。
  改动前：按 `assigned_supervisor_emails`、`project_id`、`out_task_id`、不同状态组合查询时索引不完整。
  改动后：新增 `tenant_id + status + assigned_supervisor_emails`、`tenant_id + project_id`、`tenant_id + out_task_id` 及若干状态组合索引，支撑 `supervised/project` 范围与列表查询。

- `app/models/data.py`
  改动方法：补充数据范围和统计查询索引。
  改动前：按 `user/project_id/task_id/out_task_id` 过滤及统计时索引覆盖不足。
  改动后：新增 `tenant_id + user`、`tenant_id + project_id`、`tenant_id + task_id`、`tenant_id + out_task_id` 以及统计场景组合索引，支撑数据资源范围过滤和统计聚合。

### 12.10 初始化与测试

- `scripts/init_role_permission.py`
  改动方法：在角色初始化数据中显式补齐 `data_scope/data_scope_weight`。
  改动前：初始化角色时只写角色编码、名称、描述和权限，不写数据范围字段。
  改动后：初始化脚本会根据角色编码自动为种子角色写入默认 `data_scope` 和对应权重，保证新环境初始化后角色配置完整。

- `app/tests/test_data_scope_service.py`
  改动方法：新增异步单元测试，使用 mock 方式隔离数据库依赖。
  改动前：统一数据范围服务没有自动化测试覆盖。
  改动后：补充了默认 `self`、多角色并集、`tenant` 短路、团队/督导/项目上下文构建、空范围返回空过滤、`subtask` 项目任务映射、tenant-only 缓存判定等关键测试，确保核心权限规则可回归验证。

## 13. 本次改造闭环清单

### 13.1 前端角色管理页面作为唯一配置入口

本次改造后，角色数据范围统一以前端角色管理页面配置为准，不再依赖脚本初始化或数据库手工回填作为常规流程。

建议前端至少补齐以下能力：
- 创建角色时提供 `data_scope` 选择框。
- 编辑角色时回显并允许修改 `data_scope`。
- 页面展示当前角色的 `data_scope_weight`，建议只读展示，不建议业务侧手工修改。
- 当用户只选择 `data_scope` 时，前端按默认权重自动带出对应 `data_scope_weight`。
- 历史角色也通过前端页面补齐一次并保存，完成存量数据修正。

建议选项与默认权重如下：
- `self = 10`
- `team = 20`
- `supervised = 25`
- `project = 30`
- `tenant = 40`

说明：
- 运行时真正参与授权的是 `data_scope`，未配置时会兜底为 `self`。
- `data_scope_weight` 当前仅用于默认顺序和展示，不作为最终授权依据。
- 因此前端只要确保把 `data_scope` 正确提交给后端，本次权限模型就能正常生效。

### 13.2 为什么前端配置可以替代脚本/手工回填

- 脚本或数据库手工回填只能修复某一时刻的存量数据，不能约束后续新增或编辑角色继续漏配。
- 后端已经支持 `data_scope` 能力，但如果前端没有配置入口，业务侧无法持续维护。
- 以后新增自定义角色时，只要前端统一提交 `data_scope`，就不需要再依赖额外脚本。
- 前端补齐后，角色范围配置才能形成“创建、编辑、查看、落库”的完整闭环。

### 13.3 本次改造完成后的执行要求

- 不执行脚本回填，不执行数据库批量更新，统一通过前端页面补齐角色范围。
- 上线前，需要把线上现有角色都在前端页面中补齐一次 `data_scope` 并保存。
- 后续新增或编辑角色时，前端必须始终维护 `data_scope` 字段。
- `data_scope_weight` 建议由后端按 `data_scope` 自动带出，前端只做展示或默认回显。

### 13.4 本次改造完成后的验收标准

- 所有线上角色文档都具备 `data_scope`；`data_scope_weight` 与其默认值保持一致。
- 前端角色管理页支持查看和维护 `data_scope`，并同步展示对应权重。
- 新建或编辑角色后，角色接口返回中能正确看到 `data_scope` 和 `data_scope_weight`。
- `data / task / subtask / team / ticket` 等已完成改造的模块，均按角色 `data_scope` 生效。
- 未配置范围的角色只保留兼容兜底，不再作为常态使用。
