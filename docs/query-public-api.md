# 数据查询接口（query_public）

## 基本信息
- 方法：`POST`
- 路径：`/api/v1/data/query_public`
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

### Query 参数
- `tenant_id`（可选）：组织 ID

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
```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "status": "PENDING",
    "bucket": "fastumi-delivery",
    "object_key": "delivery/query_public_exports/20260323/query_public_20260323T083000Z_xxx.jsonl",
    "tos_uri": "tos://fastumi-delivery/delivery/query_public_exports/20260323/query_public_20260323T083000Z_xxx.jsonl",
    "download_url": "https://cdn.example.com/delivery/query_public_exports/20260323/query_public_20260323T083000Z_xxx.jsonl",
    "file_format": "jsonl",
    "message": "导出任务已受理，请稍后前往返回地址下载结果文件"
  }
}
```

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

## 错误码说明
- `400`：业务参数错误（例如 `keyword_query` 少于 2 个字符）
- `422`：请求参数校验失败（例如 body 不是合法 JSON）
- `500`：服务内部异常
