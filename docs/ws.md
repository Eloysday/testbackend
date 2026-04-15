# 工单 WebSocket 推送对接文档

## 1. 连接方式

```
ws://dataplatform-qa.lumosbot.tech/api/v1/ticket/ws/{tenant_id}?token={jwt_access_token}
```

- **`tenant_id`**：可选，组织 ID。超级用户可以指定任意组织；其他角色如果不指定则默认使用自己的组织 ID。
- **认证失败**：服务端关闭连接，close code = `1008`。
- **连接建立后**：若当前用户具备 `ticket:new_notify` 或为 `superuser`，服务端会先下发一次未读提醒快照 `ticket_notify_snapshot`，用于恢复未读提醒列表和数量。

## 2. 心跳机制

- **前端发送**：字符串 `ping`。
- **服务端返回**：
  ```json
  {
    "event": "pong"
  }
  ```
- **建议**：前端可根据自身需求设置心跳间隔，以保持连接存活。

## 3. 消息格式

```json
{
  "event": "ticket_created | ticket_updated | ticket_new_notify | ticket_notify_snapshot | pong",
  "action": "create_online_help | escalate | assign | accept | verify_code | complete | return | cancel | remark",
  "ticket": { "id", "ticket_no", "reporter_id", "reporter_nickname", "status", "ticket_type", "created_at", "completed_at", "stages": [...], "tenant_id" }
}
```

- **`processing_code`**：已脱敏为 `null`。
- **`stages`**：每条记录包含 `action`, `from_status`, `to_status`, `operator_nickname`, `operated_at`, `remark`, `assignee_id`, `category_name_main/sub`, `problem_title` 等字段，记录工单历史操作。

### 3.1 `ticket_new_notify` 消息

```json
{
  "event": "ticket_new_notify",
  "action": "create_online_help",
  "ticket": { ... },
  "unread_count": 3
}
```

- **含义**：新工单提醒，通知用户有新的待处理工单。
- **触发时机**：新工单创建（`create_online_help` 或 `escalate` 动作）时，推送给具备后台权限的用户。
- **字段说明**：`unread_count` 表示当前未读新工单提醒的数量。

### 3.2 `ticket_notify_snapshot` 消息

```json
{
  "event": "ticket_notify_snapshot",
  "unread_count": 3,
  "tickets": [{ ... }, { ... }, { ... }]
}
```

- **含义**：当前用户历史未处理的新工单提醒快照。
- **触发时机**：WS 连接建立成功后立即推送一次。
- **使用场景**：后台页面重开后恢复弹窗/红点/未读数量。
- **计算规则**：返回 `last_read_at` 之后创建且当前仍为 `pending` 的工单。

## 4. 事件类型与前端处理建议

| **event**                | **含义**                       | **前端处理建议**                          |
|--------------------------|-------------------------------|------------------------------------------|
| `ticket_created`         | 新工单进入后台列表            | 刷新后台工单列表，显示最新工单。          |
| `ticket_new_notify`      | 新工单提醒                   | 弹窗/声音/红点提示，并用 `unread_count` 更新未读数。 |
| `ticket_notify_snapshot` | 历史未处理提醒快照           | 重连后恢复未读提醒列表和数量，显示未读工单。 |
| `ticket_updated`         | 工单状态或内容变更           | 刷新列表或详情，更新工单状态或操作记录。  |
| `pong`                   | 心跳响应                     | 更新连接存活状态，确认连接正常。          |

> **注意**：具备 `ticket:backend` 和 `ticket:new_notify` 权限的用户，在新工单创建时会**同时**收到 `ticket_created` 和 `ticket_new_notify` 两种事件推送。

## 5. 各 `action` 推送范围

| **action**            | **后台用户** | **上报人** | **当前处理人** | **新工单提醒** |
|-----------------------|:-----------:|:---------:|:-------------:|:-------------:|
| `create_online_help`  | ✅          | -         | -             | ✅            |
| `escalate`            | ✅          | -         | -             | ✅            |
| `assign`              | ✅          | ✅        | ✅            | -             |
| `accept`              | ✅          | ✅        | ✅            | -             |
| `verify_code`         | ✅          | ✅        | ✅            | -             |
| `complete`            | ✅          | ✅        | ✅            | -             |
| `return`              | ✅          | ✅        | ✅            | ✅            |
| `cancel`              | ✅          | ✅        | ✅            | ✅            |
| `remark`              | ✅          | ✅        | ✅            | -             |

- **后台用户**：具备 `ticket:backend` 或 `superuser` 权限的用户。
- **新工单提醒**：具备 `ticket:new_notify` 或 `superuser` 权限的用户。
- **上报人/当前处理人**：按 `user_id` 定向推送给工单的发起人或当前分配的处理人。

## 6. 弹框逻辑与目标角色

### 6.1 弹框触发时机与目标角色

- **事件类型**：只有 `ticket_new_notify` 事件会触发弹框。
- **触发时机**：
  - 新工单创建（`create_online_help` 或 `escalate` 动作）时，服务端会推送 `ticket_new_notify` 事件。
  - 用户重新连接 WS 时，若存在未读新工单提醒，服务端会推送 `ticket_notify_snapshot` 事件，前端应根据快照中的未读工单列表恢复弹框。
- **目标角色**：
  - **管理员（具备 `ticket:backend` 或 `superuser` 权限）**：
    - 管理员会收到新工单提醒 `ticket_new_notify`，因为他们通常需要关注所有新工单的进入。
    - 同时，管理员也会收到 `ticket_created` 事件，用于刷新后台列表。
  - **督导员（不具备 `ticket:new_notify` 权限）**：
    - 督导员不会收到新工单提醒 `ticket_new_notify`，以便及时响应新工单。
    - 督导员通常不具备 `ticket:backend` 权限，因此不会收到 `ticket_created` 事件，仅通过 `ticket_new_notify` 了解新工单情况。
  - **普通用户（无上述权限）**：
    - 普通用户不会收到 `ticket_new_notify` 或 `ticket_created`，因此不会触发新工单弹框。
    - 普通用户只会收到与自己作为上报人或处理人相关的 `ticket_updated` 事件，用于更新工单状态或详情。

### 6.2 弹框消失条件

- **用户操作触发消失**：
  - 当用户调用 `GET /api/v1/ticket/` 接口查看工单列表时，服务端会将用户的 `last_read_at` 更新为当前时间，从而清空未读新工单提醒。
  - 前端在调用列表接口成功后，应主动将本地未读提醒数清零，关闭所有新工单弹框，等待后续新提醒。
- **工单状态变更触发消失**：
  - 若工单状态不再是 `pending`（例如被分配、接受或完成），后续推送的 `ticket_updated` 事件会更新工单状态，前端应根据状态变化关闭对应工单的弹框。
  - 服务端计算未读提醒时，只包含状态仍为 `pending` 的工单，因此已处理工单不会出现在后续的 `ticket_notify_snapshot` 或 `ticket_new_notify` 的 `unread_count` 中。
- **手动关闭弹框**：
  - 前端可以提供手动关闭弹框的功能，但建议在用户查看工单列表后自动关闭所有弹框，以避免重复提醒。

## 7. 未读提醒持久化规则

- 服务端按用户保存 `last_read_at`（最近一次读取新工单提醒的时间）。
- 未读提醒的定义是：`last_read_at` 之后创建且当前仍为 `pending` 的工单。
- 若用户在线，会立即收到一条 `ticket_new_notify`，其中携带最新 `unread_count`。
- 若用户离线，未读记录仍会保存在服务端。
- 用户重新连接 WS 后，会立即收到 `ticket_notify_snapshot`，包含未读工单列表和数量。
- 当后台用户调用 `GET /api/v1/ticket/` 列表接口时，视为“开始处理/已查看列表”，服务端会清空该用户的未读新工单提醒。
- 清空方式是把该用户的 `last_read_at` 更新为当前时间，后续只会接收新产生的工单提醒，不会重复推送旧工单。

## 8. 权限与推送

| **权限**                | **收到的推送**                              |
|-------------------------|---------------------------------------------|
| `ticket:backend`        | `ticket_created` + `ticket_updated`         |
| `ticket:new_notify`     | `ticket_new_notify` + `ticket_notify_snapshot`（仅新工单提醒链路） |
| `superuser`             | 以上全部                                    |
| 无以上权限              | 仅自己作为上报人/处理人的 `ticket_updated` |

## 9. 状态流转

```
sh_processing → sh_resolved | pending
pending → assigned → accepted → in_progress → completed
pending → cancelled
assigned/accepted/in_progress → returned | cancelled
```

## 10. 前端建议

- 建立连接成功后，先处理 `ticket_notify_snapshot`，恢复未读弹窗列表/红点数。
- 按 `event` 分发：`ticket_created` 刷列表，`ticket_new_notify` 弹提醒，`ticket_updated` 刷列表/详情，`pong` 更新心跳状态。
- 按 `action` 展示文案：如"已分配""已完成""已退回"等。
- 用 `ticket.id` 做去重，避免重复渲染。
- 后台页面建议根据自身需求设置心跳间隔。
- 调用列表接口成功后，前端应主动将本地未读提醒数清零，关闭所有新工单弹框，等待后续新提醒。

- **新工单提醒（`ticket_new_notify`）**：只有在特定操作如 `cancel` 和 `return` 时，才会触发此事件，推送给具备 `ticket:backend` 或 `superuser` 权限的用户，通常是管理员。这意味着只有这些操作会导致弹框提醒。

- **采集端提醒（`ticket_pending_notify`）**：只有在工单状态为 `pending` 时，才会触发此事件，推送给相关处理人（通常不具备 `ticket:backend` 权限的用户），以便他们及时处理新分配的工单。
