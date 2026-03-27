# Public Query Export API

- 生产地址： http://192.168.32.64
- 测试地址： http://192.168.32.154

## 概述

`/api/v1/data/query_public` 是异步导出接口。 

它不会直接返回查询结果，而是：

1. 提交查询条件
2. 立即返回导出记录 `record_id`
3. 后台异步查询数据、生成 `jsonl` 文件并上传到 TOS
4. 调用方通过 `GET /api/v1/data/query_public/{record_id}` 查询导出状态
5. 状态变为 `SUCCESS` 后，再使用返回的 `download_url` 下载结果文件

## 结果文件格式

导出结果文件格式固定为 `jsonl`。

文件内容顺序如下：

1. 第一行：`metadata`
2. 中间多行：`data_item`
3. 最后一行：`summary`

## 1. 提交导出任务

### 请求

- 方法：`POST`
- 路径：`/api/v1/data/query_public`
<<<<<<< HEAD
- 完整示例：`http://192.168.32.64/api/v1/data/query_public`
- 鉴权：无需登录态（内网调用配合 Nginx 白名单）
- `tenant_id`：可选 query 参数，不传则按全量查询（仍过滤 `status != DELETE`）

## 接口行为
- 该接口不再直接分页返回 `data_items`
- 接口收到请求后，会异步导出全部匹配数据为 `jsonl` 文件
- 文件会上传到 TOS
- 接口会立即返回预分配好的结果地址
- 请求方可在几分钟后通过返回的 `download_url` 或 `tos_uri` 下载结果文件

说明：
- 当前实现基于服务端 `BackgroundTasks`
- 接口会先返回，但导出任务仍在当前服务进程内执行
- 如果服务在导出过程中重启，当前任务不会自动续跑

## 请求参数
=======
- Content-Type：`application/json`
- Query 参数：`tenant_id`（必填）
>>>>>>> develop

### Query 参数

<<<<<<< HEAD
### Body（JSON，可为空）
- `task_id_query`：任务外部 ID 列表（对应 `out_task_id`，OR 关系，优先级最高）
- `keyword_query`：关键字，模糊匹配 `task.name` 或 `task.en_name`（仅在 `task_id_query` 为空时生效）
- `time_range_query`：时间范围 `[start, end]`。传日期时间时必须使用带时区的 ISO 8601 格式，推荐 `2026-03-19T09:21:40.000Z`；传整天范围时可使用 `YYYY-MM-DD`；可只传开始或截止
- `urdf_evaluation`：URDF 条件列表（外层 OR，单项内 `urdf_type_query` 是 AND）
- `arm_type_query`：臂类型列表（`single` / `dual`）
- `scene_type_query`：场景类型列表
- `task_type_query`：任务类型列表（`PRO` / `GO`）
- `evaluate_status_query`：评估结果列表（`PASS` / `FAIL` / `UNKNOW`）

### `urdf_evaluation` 子结构
- `urdf_type_query`：URDF 类型数组，可选 `acone`、`realman`、`galaxea`、`franka`
- `passed`：`true` 表示上述 URDF 字段必须为 `PASS`；`false` 表示非 `PASS`

说明：
- Body 允许为空，表示按默认条件导出全部可见数据
- `time_range_query` 建议统一传带时区时间；如果传纯日期，则按业务日期处理
- 当 `task_type_query` 包含 `PRO` 时，会兼容老数据：匹配 `task_type=PRO` 或字段不存在/为空
- 过滤优先级：`task_id_query` 有值时，忽略 `keyword_query`
- `keyword_query` 保护：
  - 最少 2 个字符，否则返回 `400`
  - 关键字命中的任务最多取前 `2000` 条（防止超大 `IN`）

## 请求示例

### 1）空条件导出
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public" \
  -H "Content-Type: application/json" \
  -d '{}'
```

### 2）按任务导出
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public" \
  -H "Content-Type: application/json" \
  -d '{
    "task_id_query": ["20260303O043", "20260313O056Aa"]
  }'
```

### 3）按关键字导出
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public" \
  -H "Content-Type: application/json" \
  -d '{
    "keyword_query": "Put_the_items"
  }'
```

### 4）按租户+时间范围导出
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public?tenant_id=67b6f8d3f9d5f2c0e8a1b123" \
  -H "Content-Type: application/json" \
  -d '{
    "time_range_query": ["2026-03-19T09:21:40.000Z", "2026-03-19T10:21:40.000Z"]
  }'
```

## 返回结构
=======
| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `tenant_id` | `string` | 是 | 租户 ID。系统会按该租户读取对象存储配置，并且只导出该租户下的数据 |

### 请求体字段

请求体可以为空 `{}`。

当前实际支持的字段如下：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `keyword_query` | `string` | 否 | 关键字。模糊匹配任务名称 `task.name` 或任务英文名 `task.en_name`。仅在 `task_id_query` 未传时生效，且至少需要 2 个字符 |
| `task_id_query` | `string[]` | 否 | 任务外部 ID 列表。匹配 `data.out_task_id`，多个值之间是 OR 关系 |
| `time_range_query` | `string[]` | 否 | 时间范围 `[start, end]`。支持带时区的 ISO 8601 字符串，也支持 `YYYY-MM-DD`。过滤口径为：优先 `collect_at`，若 `collect_at` 为空则回退 `created_at` |
| `urdf_evaluation` | `object[]` | 否 | URDF 组合筛选。外层数组之间是 OR，单个对象内部的 `urdf_type_query` 之间是 AND。适合表达“同时满足多个 URDF 结果”的条件 |
| `arm_type_query` | `string[]` | 否 | 臂类型筛选。底层匹配 `data.layout`，常见值如 `single`、`dual` |
| `gripper_distribution` | `string[]` | 否 | 夹爪/设备类型筛选。底层匹配任务的 `task.device_type`，可选值如 `Portable`、`FullFunction`、`PortableTranslation`、`FullFunctionTranslation` |
| `project_distribution` | `string[]` | 否 | 项目筛选。传项目名称列表，服务端会先按 `project.name` 找项目，再过滤该项目下的数据 |
| `data_source_query` | `string[]` | 否 | 数据来源筛选。可选值 `data_factory`、`in_the_wild`。当包含 `data_factory` 时，会兼容历史空值数据 |
| `scene_type_query` | `string[]` | 否 | 场景类型筛选。底层匹配 `data.scene_type`，多个值之间是 OR 关系 |
| `evaluate_status_query` | `string[]` | 否 | 评估结果筛选。底层匹配 `data.evaluate_status`，可选值 `PASS`、`FAIL`、`UNKNOW` |

### `urdf_evaluation` 子字段说明

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `urdf_type_query` | `string[]` | 是 | URDF 类型列表，可选值如 `acone`、`realman`、`galaxea`、`franka` |
| `passed` | `boolean` | 是 | `true` 表示对应 URDF 字段必须为 `PASS`；`false` 表示对应字段不是 `PASS` |

### 请求体示例

```json
{
  "task_id_query": ["20260303O043"],
  "time_range_query": ["2026-03-19T00:00:00.000Z", "2026-03-23T23:59:59.000Z"],
  "gripper_distribution": ["Portable"],
  "project_distribution": ["FastUMI工厂项目A"],
  "data_source_query": ["data_factory"],
  "scene_type_query": ["O"],
  "evaluate_status_query": ["PASS"]
}
```

### `urdf_evaluation` 示例

```json
{
  "urdf_evaluation": [
    {
      "urdf_type_query": ["acone", "realman"],
      "passed": true
    }
  ]
}
```

### 返回示例

>>>>>>> develop
```json
{
  "code": 0,
  "msg": "success",
  "data": {
<<<<<<< HEAD
    "status": "PENDING",
    "bucket": "fastumi-delivery",
    "object_key": "delivery/query_public_exports/20260323/query_public_20260323T083000Z_xxx.jsonl",
    "tos_uri": "tos://fastumi-delivery/delivery/query_public_exports/20260323/query_public_20260323T083000Z_xxx.jsonl",
    "download_url": "https://cdn.example.com/delivery/query_public_exports/20260323/query_public_20260323T083000Z_xxx.jsonl",
    "file_format": "jsonl",
    "message": "导出任务已受理，请稍后前往返回地址下载结果文件"
=======
    "record_id": "67f1a2b3c4d5e6f7890a1234",
    "status": "PENDING",
    "bucket": "your-dis-bucket",
    "object_key": "delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "tos_uri": "tos://your-dis-bucket/delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "download_url": "https://cdn.example.com/delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "file_format": "jsonl",
    "message": "导出任务已受理，请稍后通过记录查询导出进度"
>>>>>>> develop
  }
}
```

<<<<<<< HEAD
示例文件：tos://lumos-fastumi-manager-publish/delivery/query_public_exports/20260323/query_public_20260323T132423Z_f8badbee39364482a4a99175687288fd.jsonl

返回字段说明：
- `status`：当前固定为 `PENDING`，表示导出任务已受理
- `bucket`：结果文件所在桶名
- `object_key`：结果文件对象路径
- `tos_uri`：TOS 内部定位地址
- `download_url`：可直接访问的下载地址；若未配置 CDN，则会按公网 endpoint 拼接
- `file_format`：当前固定为 `jsonl`
- `message`：提示调用方稍后下载

## 导出文件格式
- 文件格式为 `jsonl`
- 每行一个 JSON 对象
- 文件内容顺序如下：
  1. 第一行：`metadata`
  2. 中间多行：`data_item`
  3. 最后一行：`summary`

### `metadata` 示例
```json
{
  "record_type": "metadata",
  "generated_at": "2026-03-23T08:30:00+00:00",
  "query_params": {
    "task_id_query": ["20260303O043"]
  },
  "api_version": "3.0.0",
  "export_mode": "async_jsonl"
}
```

### `data_item` 示例
```json
{
  "record_type": "data_item",
  "data_id": "67d91d2f3b8c5f7c2a123456",
  "session_path": "all_raw_data/20260310/task_xxx/background/multi_session_20260310/session_000001",
  "tos_bucket": "fastumi-raw-data",
  "collect_at": "2026-03-10T07:58:00+00:00",
  "created_at": "2026-03-10T08:00:00+00:00",
  "out_task_id": "20260303O043",
  "scene_type": "W",
  "task_type": "PRO",
  "arm_type": "dual",
  "quality_info": {
    "evaluate_status": "PASS",
    "baseline1": "PASS",
    "baseline1_version": "v1.0.0",
    "baseline1_bad_reason": null,
    "urdf_acone": "PASS",
    "urdf_realman": "PASS",
    "urdf_galaxea": "UNKNOW",
    "urdf_franka": null,
    "baseline0": "PASS",
    "baseline0_version": "v1.0.0",
    "merged_status": "PASS",
    "left_fusion": 98.5,
    "right_fusion": 97.9
  }
}
```

### `summary` 示例
```json
{
  "record_type": "summary",
  "total_records": 12345,
  "evaluate_distribution": {
    "PASS": 10000,
    "FAIL": 2000,
    "UNKNOW": 345
  },
  "urdf_distribution": {
    "acone": 9000,
    "realman": 8800,
    "galaxea": 5000,
    "franka": 0
  },
  "arm_distribution": {
    "dual": 11000,
    "single": 1345
  },
  "time_range": [
    "2026-03-01T00:00:00+00:00",
    "2026-03-10T23:59:59+00:00"
  ]
}
```
=======
### 返回字段说明
>>>>>>> develop

| 字段 | 说明 |
| --- | --- |
| `record_id` | 导出记录 ID。后续所有状态查询都依赖这个值 |
| `status` | 任务当前状态。提交成功后通常初始为 `PENDING` |
| `bucket` | 结果文件所在桶名 |
| `object_key` | 结果文件在桶内的对象路径 |
| `tos_uri` | 对象存储 URI，格式为 `tos://bucket/object_key` |
| `download_url` | 结果文件下载地址。只有在对象存储或 CDN 配置可生成对外访问地址时才有值 |
| `file_format` | 当前固定为 `jsonl` |
| `message` | 当前阶段提示信息，便于调用方展示给用户 |

## 2. 查询导出状态

### 请求

- 方法：`GET`
- 路径：`/api/v1/data/query_public/{record_id}`

### 返回示例

```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "id": "67f1a2b3c4d5e6f7890a1234",
    "tenant_id": "69b36f60f248cdddf47ac564",
    "query_params": {
      "task_id_query": ["20260303O043"],
      "time_range_query": ["2026-03-19T00:00:00.000Z", "2026-03-23T23:59:59.000Z"]
    },
    "status": "RUNNING",
    "bucket": "your-dis-bucket",
    "object_key": "delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "tos_uri": "tos://your-dis-bucket/delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "download_url": "https://cdn.example.com/delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "file_format": "jsonl",
    "message": "正在导出查询结果",
    "total_records": 500000,
    "exported_count": 120000,
    "export_elapsed_seconds": null,
    "upload_elapsed_seconds": null,
    "total_elapsed_seconds": null,
    "error": null,
    "started_at": "2026-03-25T15:30:02.000000Z",
    "finished_at": null,
    "created_at": "2026-03-25T15:30:00.000000Z",
    "updated_at": "2026-03-25T15:30:40.000000Z"
  }
}
```

### 返回字段说明

| 字段 | 说明 |
| --- | --- |
| `id` | 导出记录主键 ID |
| `tenant_id` | 本次导出所属租户 ID |
| `query_params` | 本次导出的原始查询参数，会按接口实际接收内容原样记录 |
| `status` | 当前任务状态，取值见下方状态说明 |
| `bucket` | 导出结果文件所在桶名 |
| `object_key` | 导出结果文件在桶内的对象路径 |
| `tos_uri` | 结果文件的 TOS URI |
| `download_url` | 下载地址，任务成功后使用该地址下载 |
| `file_format` | 当前固定为 `jsonl` |
| `message` | 当前阶段提示语，如“等待后台执行”“正在导出查询结果”“正在上传文件”等 |
| `total_records` | 本次查询命中的总记录数 |
| `exported_count` | 当前已写入导出文件的记录数 |
| `export_elapsed_seconds` | 仅导出阶段耗时，单位秒，不含上传时间 |
| `upload_elapsed_seconds` | 上传到对象存储的耗时，单位秒 |
| `total_elapsed_seconds` | 从任务开始执行到当前结束的总耗时，单位秒 |
| `error` | 失败原因。仅在 `FAILED` 状态下通常有值 |
| `started_at` | 后台任务开始执行时间（UTC） |
| `finished_at` | 后台任务结束时间（UTC） |
| `created_at` | 导出记录创建时间（UTC） |
| `updated_at` | 导出记录最近更新时间（UTC） |

### 状态说明

| 状态 | 说明 |
| --- | --- |
| `PENDING` | 任务已受理，等待后台执行 |
| `RUNNING` | 正在导出或上传中 |
| `SUCCESS` | 导出并上传成功，可以下载结果文件 |
| `FAILED` | 导出失败，请查看 `error` 字段 |

### 进度字段说明

在 `RUNNING` 状态下，这些字段会逐步更新：

| 字段 | 说明 |
| --- | --- |
| `total_records` | 本次查询匹配到的总记录数 |
| `exported_count` | 当前已写入导出文件的记录数 |
| `message` | 当前阶段提示，例如“正在导出查询结果”或“查询结果导出完成，正在上传文件” |

当前实现中，`exported_count` 会按批次递增更新。

### 成功时

当 `status == "SUCCESS"` 时：

- 使用 `download_url` 下载结果文件
- 或使用 `bucket + object_key` 做对象存储侧处理

### 失败时

当 `status == "FAILED"` 时：

- 查看 `error` 字段
- 根据需要重新提交一次导出任务

## 3. jsonl 内容示例

### metadata 示例

```json
{
  "record_type": "metadata",
  "generated_at": "2026-03-25T15:30:05+00:00",
  "query_params": {
    "task_id_query": ["20260303O043"],
    "time_range_query": ["2026-03-19T00:00:00.000Z", "2026-03-23T23:59:59.000Z"]
  },
  "api_version": "3.0.0",
  "export_mode": "async_jsonl"
}
```

#### metadata 字段说明

| 字段 | 说明 |
| --- | --- |
| `record_type` | 固定为 `metadata`，表示这是文件头部的元信息记录 |
| `generated_at` | 服务端生成该导出文件的时间（UTC） |
| `query_params` | 本次导出实际使用的查询参数 |
| `api_version` | 当前导出文件格式对应的接口版本号 |
| `export_mode` | 当前导出模式标识，便于调用方区分同步/异步、json/jsonl 等格式 |

### data_item 示例

```json
{
  "record_type": "data_item",
  "data_id": "67f1a2b3c4d5e6f7890a1111",
  "session_path": "all_raw_data/20260323/xxx/session_001",
  "tos_bucket": "your-src-bucket",
  "collect_at": "2026-03-23T10:11:12+00:00",
  "created_at": "2026-03-23T10:12:00+00:00",
  "out_task_id": "20260303O043",
  "scene_type": "O",
  "task_type": "PRO",
  "arm_type": "single",
  "quality_info": {
    "evaluate_status": "PASS",
    "baseline1": "PASS",
    "baseline1_version": "v1",
    "baseline1_bad_reason": null,
    "urdf_acone": "PASS",
    "urdf_realman": "PASS",
    "urdf_galaxea": null,
    "urdf_franka": null,
    "baseline0": "PASS",
    "baseline0_version": "v1",
    "merged_status": "PASS",
    "left_fusion": 0.98,
    "right_fusion": 0.97
  }
}
```

#### data_item 字段说明

| 字段 | 说明 |
| --- | --- |
| `record_type` | 固定为 `data_item`，表示这是单条数据记录 |
| `data_id` | 数据主键 ID |
| `session_path` | 数据在桶内的相对路径/会话路径 |
| `tos_bucket` | 该条数据所在的源桶名称 |
| `collect_at` | 采集时间（UTC）。如有值，通常更接近真实采集发生时间 |
| `created_at` | 数据记录创建时间（UTC） |
| `out_task_id` | 任务外部 ID |
| `scene_type` | 场景类型编码 |
| `task_type` | 任务类型，如 `PRO`、`GO` |
| `data_source` | 数据来源，如 `data_factory`、`in_the_wild` |
| `arm_type` | 臂类型，如 `single`、`dual` |
| `quality_info` | 质量评估相关字段集合，见下表 |

#### quality_info 字段说明

| 字段 | 说明 |
| --- | --- |
| `evaluate_status` | 当前总评估结果 |
| `baseline1` | 离线评估结果 |
| `baseline1_version` | 离线评估版本号 |
| `baseline1_bad_reason` | 离线评估失败原因文本 |
| `urdf_acone` | `acone` 维度 URDF 评估结果 |
| `urdf_realman` | `realman` 维度 URDF 评估结果 |
| `urdf_galaxea` | `galaxea` 维度 URDF 评估结果 |
| `urdf_franka` | `franka` 维度 URDF 评估结果 |
| `baseline0` | 即时评估结果 |
| `baseline0_version` | 即时评估版本号 |
| `merged_status` | 融合状态 |
| `left_fusion` | 左臂融合分数 |
| `right_fusion` | 右臂融合分数 |

### summary 示例

```json
{
  "record_type": "summary",
  "total_records": 1280,
  "evaluate_distribution": {
    "PASS": 1000,
    "FAIL": 200,
    "UNKNOW": 80
  },
  "urdf_distribution": {
    "acone": 900,
    "realman": 850,
    "galaxea": 0,
    "franka": 0
  },
  "arm_distribution": {
    "single": 1000,
    "dual": 280
  },
  "time_range": ["2026-03-19T10:00:00", "2026-03-23T18:00:00"]
}
```

#### summary 字段说明

| 字段 | 说明 |
| --- | --- |
| `record_type` | 固定为 `summary`，表示这是文件尾部的汇总记录 |
| `total_records` | 本次导出的总记录数 |
| `evaluate_distribution` | 总评估结果分布统计，按 `evaluate_status` 聚合 |
| `urdf_distribution` | 各 URDF 字段为 `PASS` 的计数统计 |
| `arm_distribution` | 臂类型分布统计 |
| `time_range` | 本次导出数据的时间范围，基于导出记录中的最早/最晚 `created_at` 生成 |

## 调用建议

- 提交导出任务后，不要立即访问 `download_url`
- 建议每隔几秒轮询一次 `GET /api/v1/data/query_public/{record_id}`
- 在 `RUNNING` 状态下，可通过 `exported_count / total_records` 判断当前导出进度
- 当状态变为 `SUCCESS` 后再下载结果文件
- 如果是大批量数据查询，导出可能需要几分钟， 20w条数据大概45秒，以此类推。
