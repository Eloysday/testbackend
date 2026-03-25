# Public Query Export API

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
- Query 参数：`tenant_id`（必填）

### Query 参数

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `tenant_id` | `string` | 是 | 租户 ID。系统会按该租户读取 TOS 配置并执行导出 |

### 请求体字段

请求体可以为空 `{}`。

当前实际支持的字段如下：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `keyword_query` | `string` | 否 | 关键字，模糊匹配 `task.name/task.en_name`，仅在 `task_id_query` 为空时生效，至少 2 个字符 |
| `task_id_query` | `string[]` | 否 | 任务外部 ID 列表，匹配 `data.out_task_id` |
| `time_range_query` | `string[]` | 否 | 时间范围 `[start, end]`，支持带时区的 ISO 8601，也支持 `YYYY-MM-DD` |
| `urdf_evaluation` | `object[]` | 否 | URDF 组合筛选，外层 OR，单项内 `urdf_type_query` 为 AND |
| `arm_type_query` | `string[]` | 否 | 臂类型筛选，可选值如 `single`、`dual` |
| `gripper_distribution` | `string[]` | 否 | 夹爪/设备类型筛选，底层匹配 `task.device_type`，可选值如 `Portable`、`FullFunction`、`PortableTranslation`、`FullFunctionTranslation` |
| `project_distribution` | `string[]` | 否 | 项目筛选，支持项目名称列表，底层先匹配 `project.name`，再过滤 `data.project_id / task.project_id` |
| `data_source_query` | `string[]` | 否 | 数据来源筛选，可选值 `data_factory`、`in_the_wild`。当包含 `data_factory` 时会兼容旧数据的空 `data_source` |
| `scene_type_query` | `string[]` | 否 | 场景类型筛选 |
| `evaluate_status_query` | `string[]` | 否 | 评估结果筛选，可选值 `PASS`、`FAIL`、`UNKNOW` |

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
| `record_id` | 导出记录 ID，后续通过它查询导出状态 |
| `status` | 任务初始状态，通常为 `PENDING` |
| `bucket` | 结果文件所在桶名 |
| `object_key` | 结果文件对象路径 |
| `tos_uri` | 结果文件 TOS URI |
| `download_url` | 结果文件下载地址 |
| `file_format` | 当前固定为 `jsonl` |
| `message` | 提示信息 |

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

## 调用建议

- 提交导出任务后，不要立即访问 `download_url`
- 建议每隔几秒轮询一次 `GET /api/v1/data/query_public/{record_id}`
- 在 `RUNNING` 状态下，可通过 `exported_count / total_records` 判断当前导出进度
- 当状态变为 `SUCCESS` 后再下载结果文件
- 如果是大批量数据查询，导出可能需要几分钟， 20w条数据大概1分钟，以此类推。
