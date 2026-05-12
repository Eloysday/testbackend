# 多角色权限范围测试场景

本文用于验证本次“多角色权限范围”相关逻辑，重点覆盖 `data`、`team`、`task`、`ticket` 四类菜单在多角色场景下的可见范围是否符合当前实现。

## 1. 测试前准备

建议先准备同一租户下的以下账号和基础数据。

### 1.1 用户账号

- `super@demo.com`
  - 超级管理员
- `manager_read_leader@demo.com`
  - 角色：`manager_read`、`督导员`
- `leader_only@demo.com`
  - 角色：`督导员`
- `生产主管@demo.com`
  - 角色：`生产主管`
- `collector_a@demo.com`
  - 角色：`collector`
- `collector_b@demo.com`
  - 角色：`collector`
- `ticket_manager@demo.com`
  - 角色对应权限：包含 `ticket:managed_scope`
- `ticket_backend@demo.com`
  - 角色对应权限：包含 `ticket:backend`

### 1.2 组织关系

- `leader_only@demo.com` 管理一个小组，组内成员包含：
  - `leader_only@demo.com`
  - `collector_a@demo.com`
  - `collector_b@demo.com`
- `manager_read_leader@demo.com` 管理另一个小组，组内至少有 1 个成员

### 1.3 数据准备

- 在同一租户下准备多条 `data`
  - `collector_a@demo.com` 至少 2 条
  - `collector_b@demo.com` 至少 2 条
  - `leader_only@demo.com` 至少 2 条
  - `manager_read_leader@demo.com` 至少 2 条
- 准备多个 `task`
  - 至少 1 条分配给 `leader_only@demo.com`
  - 至少 1 条分配给其他督导员
- 准备多个 `team`
  - 至少 1 个由 `leader_only@demo.com` 负责
  - 至少 1 个由其他督导员负责
- 准备多个 `ticket`
  - `collector_a@demo.com`、`collector_b@demo.com` 分别提交工单
  - 至少 1 条当前处理人是 `ticket_manager@demo.com`

## 2. 数据菜单

菜单：`数据管理 > 数据列表`

接口：`GET /data/`

### 场景 2.1

- 角色：`只读管理员` + `督导员`
- 登录账号：`manager_read_leader@demo.com`
- 查看方式：打开数据列表，不传 `email`
- 预期结果：
  - 能看到当前租户下全量数据
  - 不会因为同时有 `督导员` 而缩成只看组内

### 场景 2.2

- 角色：仅 `督导员`
- 登录账号：`leader_only@demo.com`
- 查看方式：打开数据列表，不传 `email`
- 预期结果：
  - 按当前代码现状，应看到自己组内成员数据
  - 也就是至少看到 `leader_only@demo.com`、`collector_a@demo.com`、`collector_b@demo.com` 的数据

### 场景 2.3

- 角色：仅普通采集角色（采集员）
- 登录账号：`collector_a@demo.com`
- 查看方式：打开数据列表，不传 `email`
- 预期结果：
  - 只能看到 `collector_a@demo.com` 自己的数据

### 场景 2.4

- 角色：`生产主管`
- 登录账号：`生产主管@demo.com`
- 查看方式：打开数据列表，不传 `email`
- 预期结果：
  - 能看到当前租户下全量数据

### 场景 2.5

- 角色：超级管理员
- 登录账号：`super@demo.com`
- 查看方式：打开数据列表
- 预期结果：
  - 能看到不受用户范围限制的数据
  - 如果支持切换租户，应能跨租户验证

### 场景 2.6

- 角色：仅普通采集角色（采集员）
- 登录账号：`collector_a@demo.com`
- 查看方式：调用 `/data/?email=collector_b@demo.com`
- 预期结果：
  - 当前实现下要重点验证是否会看到 `collector_b@demo.com` 的数据
  - 如果能看到，记录为现有权限风险

<!-- ## 3. 小组菜单

菜单：`小组管理 > 小组列表 / 小组详情`

接口：

- `GET /team/`
- `GET /team/{team_id}`

### 场景 3.1

- 角色：`manager_read` + `督导员`
- 登录账号：`manager_read_leader@demo.com`
- 查看方式：打开小组列表
- 预期结果：
  - 由于当前 `team` 已直接复用 `has_global_data_scope`
  - 应看到当前租户全部小组

### 场景 3.2

- 角色：仅 `督导员`
- 登录账号：`leader_only@demo.com`
- 查看方式：打开小组列表
- 预期结果：
  - 只能看到自己负责的小组

### 场景 3.3

- 角色：仅 `督导员`
- 登录账号：`leader_only@demo.com`
- 查看方式：访问其他督导员负责的小组详情
- 预期结果：
  - 应提示无权查看

### 场景 3.4

- 角色：`生产主管`
- 登录账号：`生产主管@demo.com`
- 查看方式：打开小组列表、任意小组详情
- 预期结果：
  - 能看全部小组和详情 -->

## 4. 任务菜单

菜单：`任务管理 > 任务列表`

接口：`GET /task/`

### 场景 4.1

- 角色：`只读管理员` + `督导员`
- 登录账号：`manager_read_leader@demo.com`
- 查看方式：打开任务列表
- 预期结果：
  - 能看到当前租户下符合筛选条件的全部任务
  - 不会被自动限制为 `只能看被指派的任务列表`

### 场景 4.2

- 角色：仅 `督导员`
- 登录账号：`leader_only@demo.com`
- 查看方式：打开任务列表
- 预期结果：
  - 只看到分配给自己的已下发任务

### 场景 4.3

- 角色：仅普通采集角色（采集员）
- 登录账号：`collector_a@demo.com`
- 查看方式：打开任务列表
- 预期结果：
  - 结果取决于是否有 `task:list` 权限
  - 若有权限，不应因为没有 `督导员` 自动变成督导视角

## 5. 工单菜单

菜单：`工单管理 > 工单列表 / 工单统计`

接口：

- `GET /ticket/`
- `GET /ticket/{ticket_id}`
- `GET /ticket/dashboard-stats`
- `GET /ticket/top-helpers`
- `GET /ticket/category-distribution`
- `GET /ticket/trend`

### 场景 5.1

- 角色：具有 `ticket:backend` 权限（管理员，只读管理员，生产主管，交付主管）
- 登录账号：`ticket_backend@demo.com`
- 查看方式：打开工单列表
- 预期结果：
  - 能看当前租户全量工单
  - 可按 `上报人id`、`被分配人id` 做全量筛选

### 场景 5.2

- 角色（***只有督导员）：具有 `ticket:managed_scope` 权限，但没有 `ticket:backend`
- 登录账号：`ticket_manager@demo.com`
- 查看方式：打开工单列表
- 预期结果：
  - 看到自己相关工单
  - 以及自己管理内的成员提交或当前处理中的工单
  - 不是看全租户

<!-- ### 场景 5.3

- 角色：只有普通工单发起权限
- 登录账号：`collector_a@demo.com`
- 查看方式：打开工单列表
- 预期结果：
  - 只能看到自己上报的工单 -->

### 特殊场景 5.4

- 角色：具有 `ticket:managed_scope` 权限，但不是任何小组的 `督导员`  ======有该权限，但实际没有管理任何成员
- 登录账号：准备一个这类账号
- 查看方式：打开工单列表
- 预期结果：
  - 能看到自己提交的工单
  - 能看到当前分配给自己的工单
  - 看不到不属于自己、也不属于自己管理成员的工单

### 场景 5.5

- 角色（***只有督导员）：具有 `ticket:managed_scope` 权限
- 登录账号：`ticket_manager@demo.com`
- 查看方式：打开工单统计菜单
- 预期结果：
  - 统计范围应为自己 + 自己管理内的成员
  - 不是全租户统计

### 场景 5.6

- 角色 ：具有 `ticket:backend` 权限（管理员，只读管理员，生产主管，交付主管）
- 登录账号：`ticket_backend@demo.com`
- 查看方式：打开工单统计菜单
- 预期结果：
  - 统计范围应为当前租户全量工单

## 6. 多角色优先级验证

### 场景 6.1

- 角色：`督导员` + `manager_read`
- 菜单：数据列表、小组列表、任务列表
- 预期结果：
  - 数据列表：走全局数据范围
  - 小组列表：走全局小组范围
  - 任务列表：不再被督导员收窄

### 场景 6.2

- 角色：`督导员` + `ticket:managed_scope`
- 菜单：工单列表
- 预期结果：
  - 是否能看组内工单，取决于 `ticket:managed_scope`
  - 不是因为 `督导员` 角色名本身直接放大

### 场景 6.3

- 角色：`督导员` + `ticket:backend`
- 菜单：工单列表、工单统计
- 预期结果：
  - 直接走工单全局范围
  - `督导员` 身份不再重要

## 7. 测试结论记录建议

每条场景建议记录以下内容：

- 测试账号
- 角色列表
- 权限列表
- 所属租户
- 所属小组
- 请求菜单或接口
- 实际返回的数据归属人
- 是否符合预期
- 如不符合，附接口参数和返回示例
