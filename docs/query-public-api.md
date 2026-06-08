# Public Query Export API

- 生产地址： http://192.168.32.64
- 注：蓝色标记为即将发布的新功能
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
- Content-Type：`application/json`
- Query 参数：`tenant_id`（可选）

### Query 参数

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `tenant_id` | `string` | 否 | 租户 ID。传入时只导出该租户下的数据，并使用该租户默认上传配置；不传时跨租户查询，并使用系统中最早创建组织的默认上传配置生成导出文件 |

- tenant_id: 69b001bb14ab30eb5f9dc29d (鹿明数采厂)

### 请求体字段

请求体可以为空 `{}`。

当前实际支持的字段如下：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `keyword_query` | `string \| string[]` | 否 | 关键字或关键字列表。模糊匹配任务名称 `task.name`、任务英文名 `task.en_name`、数据英文描述 `data.task_prompt`、数据中文描述 `data.description`。仅在 `task_id_query` 未传时生效；传多个关键字时为 OR 关系 |
| `task_id_query` | `string[]` | 否 | 任务外部 ID 列表。匹配 `data.out_task_id`，多个值之间是 OR 关系；优先级高于 `keyword_query` |
| `time_range_query` | `string[]` | 否 | 时间范围 `[start, end)`，包前不包后。若传此字段，必须同时传起始和结束两个非空值。日期时间必须使用带时区的 ISO 8601 字符串，例如 `2026-03-19T09:21:40.000Z`、`2026-03-19T17:21:40+08:00`；整天范围可使用 `YYYY-MM-DD`，且月份、日期必须零补齐，例如 `2026-01-01` 合法、`2026-1-1` 非法。格式不合法时返回 400；若起始时间晚于结束时间，也返回 400。过滤口径为：优先 `collect_at`，若 `collect_at` 为空则回退 `created_at`。例如传 `["2026-03-30", "2026-04-01"]` 表示包含 2026-03-30 和 2026-03-31 两整天；传 `["2026-03-30", "2026-03-31"]` 只包含 2026-03-30 这一天 |
| `urdf_evaluation` | `object[]` | 否 | URDF 组合筛选。外层数组之间是 OR，单个对象内部的 `urdf_type_query` 之间是 AND。适合表达“同时满足多个 URDF 结果”的条件 |
| `arm_type_query` | `string[]` | 否 | 臂类型筛选。底层匹配 `data.layout`，常见值如 `single`、`dual` |
| `gripper_query` | `string[]` | 否 | 夹爪/设备类型筛选。底层匹配任务的 `task.device_type`，可选值如 `Portable`、`FullFunction`、`PortableTranslation`、`FullFunctionTranslation`、`OnlyEgo`、`TOUCH`、`MOS` |
| `project_query` | `string[]` | 否 | 项目筛选。传项目名称列表，服务端会先按 `project.name` 找项目，再过滤该项目下的数据 |
| `data_source_query` | `string[]` | 否 | 数据来源筛选。可选值 `data_factory`、`in_the_wild`。当包含 `data_factory` 时，会兼容历史空值数据 |
| `task_usage_type_query` | `string[]` | 否 | 任务用途类型筛选。可选值 `PROD`、`TEST`。不传、传 `null` 或空数组时默认按 `PROD` 过滤；如需跨生产/测试查询请传 `["PROD","TEST"]` |
| `data_type_query` | `string[]` | 否 | 数据类型筛选。底层匹配 `data.data_type`，多个值之间是 OR 关系，例如 `UMI`、`MOS` |
| `scene_type_query` | `string[]` | 否 | 场景类型筛选。底层匹配 `data.scene_type`，多个值之间是 OR 关系 |
| `baseline0_query` | `string[]` | 否 | 即时评估结果筛选。底层匹配 `data.baseline0`，可选值 `PASS`、`FAIL`、`UNKNOW` |
| `baseline1_query` | `string[]` | 否 | 离线评估结果筛选。底层匹配 `data.baseline1`，可选值 `PASS`、`FAIL`、`UNKNOW` |
| `evaluate_status_query` | `string[]` | 否 | 评估结果筛选。底层匹配 `data.evaluate_status`，可选值 `PASS`、`FAIL`、`UNKNOW` |
| `vePFS` | `boolean` | 否 | 是否将命中的 session 目录同步到 vePFS。默认 `false`。为 `true` 时，结果文件里的 `session_path` 会改为 vePFS内完整路径 |

### `urdf_evaluation` 子字段说明

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `urdf_type_query` | `string[]` | 是 | URDF 类型列表，可选值如 `acone`、`realman`、`galaxea`、`franka` |
| `passed` | `boolean` | 是 | `true` 表示对应 URDF 字段必须为 `PASS`；`false` 表示对应字段不是 `PASS` |

### 请求体示例

时间范围说明：

- `time_range_query` 采用 `[start, end)` 语义，即开始时间包含、结束时间不包含。
- 若传 `time_range_query`，必须传完整的 `[start, end]` 两个非空值，不能只传一边，也不能传 `null`。
- 当传 `YYYY-MM-DD` 时，会按该日期当天 `00:00:00` 解释，且月份、日期必须零补齐；例如 `2026-01-01` 合法，`2026-1-1` 会返回 400。
- 当传日期时间时，必须使用带时区的 ISO 8601 格式；`2026-06-30 00:00:00` 这类不带 `T`、不带时区的写法会返回 400。
- 如果同时传 `start` 和 `end`，则 `start` 不能晚于 `end`。
- 如果要表达“包含某天整天”，结束日期应传到下一天。
- 例如：
  - `["2026-02-25", "2026-03-04"]` 表示包含 2026-02-25、26、27、28、2026-03-01、02、03，不包含 2026-03-04
  - `["2026-03-30", "2026-04-01"]` 表示完整覆盖 2026-03-30 和 2026-03-31 两天

```json
{
  "task_id_query": ["20260303O043"],
  "time_range_query": ["2026-03-19T00:00:00.000Z", "2026-03-23T23:59:59.000Z"],
  "gripper_query": ["Portable"],
  "project_query": ["FastUMI工厂项目A"],
  "data_source_query": ["data_factory"],
  "task_usage_type_query": ["PROD"],
  "data_type_query": ["UMI"],
  "scene_type_query": ["O"],
  "baseline0_query": ["PASS"],
  "baseline1_query": ["PASS"],
  "evaluate_status_query": ["PASS"],
  "vePFS": true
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

```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "record_id": "67f1a2b3c4d5e6f7890a1234",
    "status": "PENDING",
    "bucket": "your-dis-bucket",
    "object_key": "delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "tos_uri": "tos://your-dis-bucket/delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "download_url": "https://cdn.example.com/delivery/query_public_exports/20260325/query_public_20260325153000_abcd1234.jsonl",
    "file_format": "jsonl",
    "message": "导出任务已受理，请稍后通过记录查询导出进度"
  }
}
```


### 返回字段说明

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

### 导出文件位置说明

- 服务端会按默认规则生成导出结果文件路径
- 返回体中的 `bucket / object_key / tos_uri / download_url` 以服务端实际生成的导出地址为准

### `vePFS` 使用说明

- 不传 `vePFS` 时，默认按 `false` 处理，导出行为与原来一致
- `vePFS=true` 时，服务端会把命中的 `session_path` 对应目录按 `<vepfs_base_path>/<桶名>/<session_path>/...` 同步到 vePFS
- 服务端会在 vePFS 中单独维护下载完成标记，不会往原始 session 目录里写额外文件
- 如果同一个 `<桶名>/<session_path>` 已存在完成标记，则直接复用，不重复下载
- `vePFS=true` 时，结果文件中的 `session_path` 会写成 vePFS 中该 session 目录的完整路径
- 示例： `/lumos_fastumi_manager_data/onestar-tos-vla/all_raw_data/20260127/task_20260125O012_Scaffold_handover_and_alignment_8/background_01/multi_sessions_20260127_151909/session_004`
- 比如算力机器挂载的vePFS目录是/lumos-vePFS, 那么实际的访问路径就是`/lumos-vePFS/lumos_fastumi_manager_data/onestar-tos-vla/all_raw_data/20260127/task_20260125O012_Scaffold_handover_and_alignment_8/background_01/multi_sessions_20260127_151909/session_004`
- 如果需要下载的大概每条下载到vepfs上5秒，已下载过得不耗时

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
      "time_range_query": ["2026-03-19T00:00:00.000Z", "2026-03-23T23:59:59.000Z"],
      "data_type_query": ["UMI"]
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
    "time_range_query": ["2026-03-19T00:00:00.000Z", "2026-03-23T23:59:59.000Z"],
    "data_type_query": ["UMI"]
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
| `task_type` | 任务类型，如 `PRO`、`GO`、`TOUCH`、`MOS`、`Ego` |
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
