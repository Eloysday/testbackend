# 多角色数据权限范围设计

## 1. 背景

当前一个账号可能拥有多个角色，例如：

```text
collector
team_leader
supervisor
manager
admin
...
```

不同角色对应的数据查询范围不同。如果只按用户拥有的某一个角色过滤，会出现歧义：

```text
一个用户同时是采集员和督导员，数据查询到底看自己的数据，还是看自己督导的任务数据？
一个用户同时是组长和管理员，是否应该看全组织数据？
```

因此需要一套明确规则，统一解决多角色下的数据查询范围。

## 2. 设计目标

- 支持一个用户拥有多个角色。
- 不在业务代码里硬编码具体角色名，例如 `manager`、`team_leader`、`collector`。
- 数据范围由角色配置决定。
- 多角色冲突时，有明确优先级。
- 未来新增角色时，尽量只改数据库配置，不改代码。
- 支持组长范围和督导范围不同的业务语义。

## 3. 角色表新增字段

在 `role` 表增加两个字段：

```python
data_scope: str
data_scope_weight: int
```

字段含义：

```text
data_scope
表示该角色对应的数据查询范围。

data_scope_weight
表示该角色的数据范围优先级。数值越大，优先级越高。
```

## 4. data_scope 枚举

建议定义以下枚举：

```text
self（10）
仅本人数据。

team（20）
小组范围数据。

supervised（25）
督导范围数据。

tenant（30）
当前组织全部数据。

all（40）
跨组织全部数据。
```

## 5. 推荐权重

```text
self        = 10
team        = 20
supervised  = 25
tenant      = 30
all         = 40
```

说明：

```text
权重越大，数据范围越大，多个角色同时存在时优先生效。
```

角色映射示例：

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
data_scope = tenant
data_scope_weight = 30

manager:
data_scope = tenant
data_scope_weight = 30

manager_read:
data_scope = tenant
data_scope_weight = 30

delivery_supervisor:
data_scope = tenant
data_scope_weight = 30

superuser:
data_scope = all
data_scope_weight = 40
```

说明：

```text
supervisor 是角色编码，supervised 是数据范围枚举，两者不是同一个概念。
supervisor 角色应映射到 tenant，不应映射到 supervised。
```

## 6. 多角色决策规则

用户拥有多个角色时：

```python
effective_role = max(user_roles, key=lambda role: role.data_scope_weight)
effective_data_scope = effective_role.data_scope
```

即：

```text
取 data_scope_weight 最大的角色作为当前用户的数据范围来源。
```

示例：

```text
用户角色：collector + supervisor

collector:
data_scope = self
data_scope_weight = 10

supervisor:
data_scope = tenant
data_scope_weight = 30

最终：
effective_data_scope = tenant
```

## 7. 各 data_scope 的过滤语义

### self

仅查看本人数据。

适用于普通采集员。

过滤逻辑：

```python
data.user == current_user.email
```

Mongo 查询示例：

```js
{
  user: current_user.email
}
```

### team

查看小组范围数据。

适用于小组长。

过滤逻辑：

```python
team_member_emails = 查询当前用户负责的小组成员邮箱
data.user in team_member_emails
```

Mongo 查询示例：

```js
{
  user: { $in: team_member_emails }
}
```

注意：

```text
team 表示组织结构上的小组范围，不等同于督导指派范围。
```

### supervised

查看督导范围数据。

适用于 `team_leader` 等通过任务督导指派关系查看数据的角色。

建议按任务上的督导指派关系过滤。

注意：

```text
supervised 是数据范围枚举，不等于 supervisor 角色。
```

如果任务表有：

```python
assigned_supervisor_emails: list[str]
```

则过滤逻辑为：

```python
task.assigned_supervisor_emails contains current_user.email
data.task_id in supervised_task_ids
```

Mongo 查询示例：

```js
const supervisedTaskIds = db.task.find(
  {
    tenant_id: current_tenant_id,
    status: { $ne: "DELETE" },
    assigned_supervisor_emails: current_user.email
  },
  { _id: 1 }
).map(t => t._id)

{
  task_id: { $in: supervisedTaskIds }
}
```

为兼容历史数据，也可以同时按 `out_task_id` 过滤：

```js
{
  $or: [
    { task_id: { $in: supervisedTaskIds } },
    { out_task_id: { $in: supervisedOutTaskIds } }
  ]
}
```

### tenant

查看当前组织全部数据。

适用于组织管理员、项目经理等角色。

过滤逻辑：

```python
data.tenant_id == current_tenant_id
```

Mongo 查询示例：

```js
{
  tenant_id: current_tenant_id
}
```

### all

查看所有组织数据。

适用于平台超级管理员。

过滤逻辑：

```text
不追加 tenant_id / user / task 范围限制。
```

Mongo 查询示例：

```js
{}
```

## 8. 建议实现方式

### 8.1 角色模型

```python
class Role(Document):
    code: str
    name: str
    permissions: list[str] = []

    data_scope: str = "self"
    data_scope_weight: int = 10
```

### 8.2 数据范围枚举

```python
class DataScope(str, Enum):
    SELF = "self"
    TEAM = "team"
    SUPERVISED = "supervised"
    TENANT = "tenant"
    ALL = "all"
```

### 8.3 获取用户有效数据范围

```python
async def get_effective_data_scope(user: User) -> str:
    roles = await Role.find({"code": {"$in": user.roles}}).to_list()

    if not roles:
        return "self"

    effective_role = max(
        roles,
        key=lambda role: getattr(role, "data_scope_weight", 0) or 0,
    )

    return getattr(effective_role, "data_scope", None) or "self"
```

### 8.4 构造数据过滤条件

```python
async def build_data_scope_filter(user: User, tenant_id: Optional[ObjectId]):
    data_scope = await get_effective_data_scope(user)

    if data_scope == "all":
        return {}

    if data_scope == "tenant":
        return {"tenant_id": tenant_id}

    if data_scope == "self":
        return {
            "tenant_id": tenant_id,
            "user": user.email,
        }

    if data_scope == "team":
        member_emails = await TeamService.get_member_emails_by_leader(user.id)
        return {
            "tenant_id": tenant_id,
            "user": {"$in": member_emails},
        }

    if data_scope == "supervised":
        tasks = await Task.find(
            {
                "tenant_id": tenant_id,
                "status": {"$ne": "DELETE"},
                "assigned_supervisor_emails": user.email,
            }
        ).to_list()

        task_ids = [task.id for task in tasks]
        out_task_ids = [task.out_task_id for task in tasks if task.out_task_id]

        return {
            "tenant_id": tenant_id,
            "$or": [
                {"task_id": {"$in": task_ids}},
                {"out_task_id": {"$in": out_task_ids}},
            ],
        }

    return {
        "tenant_id": tenant_id,
        "user": user.email,
    }
```

## 9. 接口接入建议

所有涉及数据范围的查询统一调用：

```python
scope_filter = await build_data_scope_filter(current_user, tenant_id)
```

然后与业务查询条件合并：

```python
query = {
    **business_filter,
    **scope_filter,
}
```

如果业务查询本身已经有 `$or` 或 `$and`，建议使用 `$and` 合并，避免覆盖：

```python
query = {
    "$and": [
        business_filter,
        scope_filter,
    ]
}
```

## 10. 需要接入的接口范围

建议优先接入这些接口：

```text
数据列表查询
数据详情查询
数据导出
今日排期相关查询
历史排期相关查询
任务列表中涉及数据统计的部分
首页统计接口
交付预览 / 交付数据查询
```

注意：

```text
public_query 如果是公开接口或系统级接口，需要单独评估是否使用 current_user。
如果没有登录态，则不能使用用户角色过滤，只能按 tenant_id、接口参数或系统策略过滤。
```

## 11. 默认值与兼容策略

为了兼容已有角色，建议给现有角色补默认值：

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
data_scope = tenant
data_scope_weight = 30

manager:
data_scope = tenant
data_scope_weight = 30

manager_read:
data_scope = tenant
data_scope_weight = 30

delivery_supervisor:
data_scope = tenant
data_scope_weight = 30

superuser:
data_scope = all
data_scope_weight = 40
```

如果某个角色缺少配置：

```text
data_scope 默认 self
data_scope_weight 默认 10
```

这样默认最小权限，避免误放大数据范围。

## 12. 安全建议

- 不建议继续在代码里通过角色名判断数据范围。
- 不建议多个角色时取最小范围，会导致管理员叠加采集员角色后权限异常变小。
- 不建议只加 `weight` 不加 `data_scope`，因为权重只能表示优先级，不能表达过滤语义。
- 所有数据查询接口应统一使用一个 `DataScopeService` 或类似模块，避免每个接口重复实现。
- 对 `all` 范围要谨慎授权，只给平台超级管理员。
- 日志中可以记录本次查询使用的 `effective_data_scope`，方便排查权限问题。

## 13. 后续可扩展

未来如果出现更多范围，可以继续扩展：

```text
project
只看负责项目的数据。

workstation
只看绑定工位的数据。

custom
自定义数据范围。
```

只需要新增 `data_scope` 枚举及对应过滤逻辑，不需要改已有角色判断逻辑。

