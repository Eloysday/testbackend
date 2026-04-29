# `/api/v1/auth/login` 与 `/api/v1/statistics/overview` 接口文档
- baseurl: https://dataplatform.lumosbot.tech

## 1. 登录接口

### 概述

用于用户登录并返回访问令牌、刷新令牌、租户信息、角色和权限信息。

### 请求

- 方法：`POST`
- 路径：`/api/v1/auth/login`
- Content-Type：`application/x-www-form-urlencoded`
- 限流：`120 次 / 分钟`

### 请求参数

该接口通过表单提交。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `username` | `string` | 是 | 登录用户名。当前系统实际使用邮箱登录 |
| `password` | `string` | 是 | 登录密码 |

### 请求示例

```bash
curl -X POST 'https://dataplatform.lumosbot.tech/api/v1/auth/login' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'username=demo@lumosbot.tech' \
  --data-urlencode 'password=your_password'
```

### 返回示例

```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "accessToken": "eyJhbGciOiJIUzI1NiIs...",
    "tokenType": "bearer",
    "refreshToken": "eyJhbGciOiJIUzI1NiIs...",
    "expires": "2026-04-22T08:30:00+00:00",
    "tenant_id": "69b001bb14ab30eb5f9dc29d",
    "tenant_name": "鹿明数采厂",
    "team_id": "69d61ea888e8649c882fef5d",
    "team_name": "采集一组",
    "is_team_leader": false,
    "avatar": "",
    "username": "demo@lumosbot.tech",
    "nickname": "demo",
    "roles": [
      "collector"
    ],
    "permissions": [
      "statistics:total",
      "data:add"
    ]
  }
}
```

### 返回字段说明

顶层统一返回结构：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `int` | 业务状态码，`0` 表示成功 |
| `msg` | `string` | 提示信息 |
| `data` | `object` | 登录成功后的业务数据 |

`data` 字段说明：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `accessToken` | `string` | 访问令牌 |
| `tokenType` | `string` | 固定为 `bearer` |
| `refreshToken` | `string` | 刷新令牌 |
| `expires` | `string` | `accessToken` 过期时间，UTC ISO 8601 格式 |
| `tenant_id` | `string \| null` | 所属租户 ID |
| `tenant_name` | `string \| null` | 所属租户名称 |
| `team_id` | `string \| null` | 所属小组 ID |
| `team_name` | `string \| null` | 所属小组名称 |
| `is_team_leader` | `boolean` | 是否为组长 |
| `avatar` | `string` | 头像地址 |
| `username` | `string` | 当前返回的是用户邮箱 |
| `nickname` | `string` | 用户昵称，若为空则回退为邮箱 |
| `roles` | `string[]` | 角色编码列表。超级管理员会被覆盖为 `["admin"]` |
| `permissions` | `string[]` | 权限编码列表。超级管理员会被覆盖为 `["*:*:*"]` |

### 说明

- 登录校验失败时，接口会返回统一结构，通常表现为 `code != 0`。
- `username` 参数名虽然叫 `username`，但当前业务实际按邮箱认证。
- 返回的权限是根据用户角色实时聚合出来的。

---

## 2. 统一总览统计接口

### 概述

返回数据总量、未评估数、即时评估通过数、离线评估通过数、最终评估通过数、通过率以及对应时长统计。

### 请求

- 方法：`GET`
- 路径：`/api/v1/statistics/overview`
- 权限要求：`statistics:total`

### Query 参数

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `target_date` | `string` | 否 | 指定某一天，格式 `YYYY-MM-DD` |
| `start_date` | `string` | 否 | 指定开始日期，格式 `YYYY-MM-DD` |
| `end_date` | `string` | 否 | 指定结束日期，格式 `YYYY-MM-DD` |

### 时间过滤规则

- `target_date` 优先级最高。传了 `target_date` 时，忽略 `start_date/end_date`。
- 只传 `start_date` 时，表示统计从该日开始的数据。
- 只传 `end_date` 时，表示统计截至该日之前的数据。

### 统计过滤规则

接口默认排除以下数据：

- `status = DELETE`
- 测试任务数据，即 `task_usage_type = TEST`

如果当前登录用户带租户上下文，则只统计当前租户下的数据。

### 请求示例

查询全部统计：

```bash
curl -X GET 'http://localhost:8001/api/v1/statistics/overview' \
  -H 'Authorization: Bearer YOUR_TOKEN'
```

查询某一天的统计：

```bash
curl -X GET 'http://localhost:8001/api/v1/statistics/overview?target_date=2026-04-22' \
  -H 'Authorization: Bearer YOUR_TOKEN'
```

查询时间段统计：

```bash
curl -X GET 'http://localhost:8001/api/v1/statistics/overview?start_date=2026-04-01&end_date=2026-04-22' \
  -H 'Authorization: Bearer YOUR_TOKEN'
```

### 返回示例

```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "total_data_count": 1000,
    "total_unevaluated_data_count": 200,
    "total_instant_passed_data_count": 800,
    "instant_pass_rate": 0.8,
    "total_offline_passed_data_count": 750,
    "offline_pass_rate": 0.75,
    "total_evaluate_passed_data_count": 700,
    "evaluate_pass_rate": 0.7,
    "total_data_duration": 36000,
    "total_instant_passed_data_duration": 28800,
    "total_offline_passed_data_duration": 27000,
    "total_evaluate_passed_data_duration": 25200
  }
}
```

### 返回字段说明

顶层统一返回结构：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `int` | 业务状态码，`0` 表示成功 |
| `msg` | `string` | 提示信息 |
| `data` | `object` | 总览统计结果 |

`data` 字段说明：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `total_data_count` | `int` | 总数据量 |
| `total_unevaluated_data_count` | `int` | 未评估总量，统计口径为 `baseline1` 为空或空字符串 |
| `total_instant_passed_data_count` | `int` | 即时评估通过总量，统计口径为 `baseline0 = PASS` |
| `instant_pass_rate` | `float` | 即时评估通过率，值域 `0-1`，计算公式为 `即时通过数 / 总数据量` |
| `total_offline_passed_data_count` | `int` | 离线评估通过总量，统计口径为 `baseline1 = PASS` |
| `offline_pass_rate` | `float` | 离线评估通过率，值域 `0-1`，计算公式为 `离线通过数 / 已评估数`，其中 `已评估数 = 总数据量 - 未评估总量` |
| `total_evaluate_passed_data_count` | `int` | 最终评估通过总量，统计口径为 `baseline1 = PASS` 且 `evaluate_status = PASS` |
| `evaluate_pass_rate` | `float` | 最终评估通过率，值域 `0-1`，计算公式为 `最终通过数 / 已评估数`，其中 `已评估数 = 总数据量 - 未评估总量` |
| `total_data_duration` | `int` | 总时长，单位秒 |
| `total_instant_passed_data_duration` | `int` | 即时评估通过数据的总时长，单位秒 |
| `total_offline_passed_data_duration` | `int` | 离线评估通过数据的总时长，单位秒 |
| `total_evaluate_passed_data_duration` | `int` | 最终评估通过数据的总时长，单位秒 |

### 说明

- 通过率字段都是小数，不是百分比。例如 `0.75` 表示 `75%`。
- 时长字段单位统一为秒。
- 如果总数据量为 `0`，即时评估通过率返回 `0.0`。
- 如果已评估数为 `0`，离线评估通过率和最终评估通过率都会返回 `0.0`。
- 该接口只统计当前权限和当前租户范围内可见的数据。
