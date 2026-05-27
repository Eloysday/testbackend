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