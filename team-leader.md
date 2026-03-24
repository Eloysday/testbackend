# 组长权限系统 - 需求分析与实施方案

## 一、现状分析

### 现有架构
- **技术栈**：FastAPI + MongoDB (Beanie ODM) + fastapi-users
- **权限体系**：RBAC（角色-权限），已有角色：
  - `manager` - 管理员（增删改查全权限）
  - `manager_read` - 管理者只读
  - `delivery_manager` - 交付员
  - `collector` - 数采员（只能查看排期和上传数据）
- **数据隔离**：通过 `tenant_id`（组织级别），无小组级别隔离
- **预留代码**：`dal.py` 中已有 `team_id` / `is_team_leader` 判断逻辑，但 User 模型中尚未添加这些字段

### 关键数据关系
```
Task（任务） → SubTask（排期/子任务） → Data（采集数据）
     ↓                  ↓                    ↓
  tenant_id          user (email)        user (email)
```

> SubTask 和 Data 通过 `user`（email）关联到采集员，没有 `team_id` 字段。

---

## 二、需求定义

### 组长角色能力
| 能力 | 说明 |
|------|------|
| 查看组员任务 | 查看本组成员被分配的排期（SubTask） |
| 查看上传状态 | 查看本组成员的数据上传情况（Data） |
| 查看采集截图 | 查看排期中的 `image_ids` 截图信息 |

### 数据隔离要求
- 组长只能看到**本小组成员**产生的数据
- 管理员/超级用户可看全部数据
- 普通组员只能看自己的数据

---

## 三、实施方案

### 1. 新建 Team 模型

**文件**: `app/models/team.py`
```python
class Team(Document):
    name: str                                    # 小组名称
    tenant_id: PydanticObjectId                 # 归属组织
    leader_id: Optional[PydanticObjectId]       # 组长用户ID
    member_ids: List[PydanticObjectId]          # 组员用户ID列表（含组长）
    created_at: datetime
    updated_at: datetime
```
<!-- -->
### 2. 更新 User 模型

**文件**: `app/models/user.py`

```diff
  class User(BeanieBaseUser, Document):
      ...
+     team_id: Optional[PydanticObjectId] = Field(None, description="所属小组id")
+     is_team_leader: bool = Field(default=False, description="是否组长")
```

### 3. 数据隔离实现

**文件**: `app/core/dal.py`

核心逻辑：组长查询时，先查出同组所有成员 email 列表，用 `{"user": {"$in": [emails]}}` 过滤。

```python
async def get_data_filter(current_user):
    filter_query = {}
    # 组织级隔离
    if current_user.tenant_id:
        filter_query["tenant_id"] = current_user.tenant_id
    # 小组级隔离
    if current_user.team_id:
        if current_user.is_team_leader:
            # 组长：查出组内所有成员 email
            team = await Team.get(current_user.team_id)
            member_users = await User.find({"_id": {"$in": team.member_ids}}).to_list()
            emails = [u.email for u in member_users]
            filter_query["user"] = {"$in": emails}
        else:
            # 普通组员：只看自己
            filter_query["user"] = current_user.email
    return filter_query
```

### 4. 新增权限和角色

**文件**: `init_role_permission.py`

新增权限：
```python
{"code": "team:add", "name": "创建小组"}
{"code": "team:list", "name": "小组列表"}
{"code": "team:read", "name": "小组详情"}
{"code": "team:update", "name": "修改小组"}
{"code": "team:delete", "name": "删除小组"}
```

新增角色：
```python
{
    "code": "team_leader",
    "name": "组长",
    "description": "小组组长，可查看本组数据",
    "permissions": [
        "task:list", "task:read",
        "subtask:list", "subtask:read",
        "data:list", "data:read",
        "statistics:total", "statistics:daily_total",
        "team:read",
    ]
}
```

### 5. Team CRUD API

**文件**: `app/api/v1/team.py`

| 接口 | 方法 | 权限 | 说明 |
|------|------|------|------|
| `/team/` | POST | `team:add` | 创建小组 |
| `/team/` | GET | `team:list` | 小组列表 |
| `/team/{id}` | GET | `team:read` | 小组详情 |
| `/team/{id}` | PUT | `team:update` | 修改小组 |
| `/team/{id}` | DELETE | `team:delete` | 删除小组 |
| `/team/{id}/members` | POST | `team:update` | 添加组员 |
| `/team/{id}/members` | DELETE | `team:update` | 移除组员 |
| `/team/{id}/leader` | PUT | `team:update` | 设置组长 |

### 6. 其他需修改文件

| 文件 | 修改内容 |
|------|---------|
| `app/schemas/team_schema.py` | 新建 Team 的请求/响应 Schema |
| `app/services/team_service.py` | 新建 Team CRUD + 成员管理 Service |
| `app/schemas/user_schema.py` | UserRead/UserProfile 增加 team 字段 |
| `app/main.py` | 注册 Team 模型和路由 |
| `app/api/v1/auth.py` | 登录返回 team_id/team_name/is_team_leader |
| `app/api/v1/user.py` | /profile 返回 team 信息 |
| `app/api/v1/sub_task.py` | 排期查询增加组长数据过滤 |
| `app/api/v1/data.py` | 数据查询增加组长数据过滤 |
| `app/api/v1/statistics.py` | 统计查询增加组长数据过滤 |

---

## 四、文件变更总览

| 类型 | 文件 | 说明 |
|------|------|------|
| **新建** | `app/models/team.py` | Team 模型 |
| **新建** | `app/schemas/team_schema.py` | Team Schema |
| **新建** | `app/services/team_service.py` | Team Service |
| **新建** | `app/api/v1/team.py` | Team API |
| 修改 | `app/models/user.py` | +team_id, +is_team_leader |
| 修改 | `app/schemas/user_schema.py` | +team 相关字段 |
| 修改 | `app/core/dal.py` | 组长数据过滤逻辑 |
| 修改 | `app/main.py` | 注册模型和路由 |
| 修改 | `app/api/v1/auth.py` | 登录返回 team 信息 |
| 修改 | `app/api/v1/user.py` | profile 返回 team 信息 |
| 修改 | `app/api/v1/sub_task.py` | 数据过滤 |
| 修改 | `app/api/v1/data.py` | 数据过滤 |
| 修改 | `app/api/v1/statistics.py` | 数据过滤 |
| 修改 | `init_role_permission.py` | 新增组长角色和权限 |

---

## 五、验证计划

1. 启动服务确认无报错
2. 通过 Swagger UI 验证 Team CRUD 接口
3. 创建小组 → 添加组员 → 设置组长
4. 用组长账号登录，验证排期/数据/统计只返回本组数据
5. 用管理员账号确认可看全部数据
6. 合并 `add-team-leader-system` 分支到 `main`

测试团队管理和成员分配（管理员视角）

<!-- 进入【团队管理】模块（测试 POST /api/v1/team/ 接口）：
创建一个新小组，例如叫 数据标注一组。
使用 POST /api/v1/team/{team_id}/leader/{user_id} 将一个测试账户（例如 leader@test.com）设为组长。
使用 POST /api/v1/team/{team_id}/members 将另一个账户（例如 member1@test.com）加入这个小组。
验证组成员看到自己数据（组员视角）

切换登录 member1@test.com。
查看个人信息接口 (/api/v1/user/profile)，应返回 team_name: 数据标注一组 和 is_team_leader: false。
查看数据列表或排期列表，只能看到该账户 user="member1@test.com" 上传和处理的数据。
验证组长看到本组成员的数据（组长视角）

切换登录 leader@test.com。
查看个人信息接口 (/api/v1/user/profile)，应返回 is_team_leader: true。
进入数据列表首页或统计分析首页，应该能看到 member1@test.com 上传的数据以及它的合格率/任务进度，但无法看到其他隔离团队员工甚至无小组员工的数据。
组长没有权限进入用户管理页面修改其他人，也就是保证了纯粹的查看权限隔离。 -->