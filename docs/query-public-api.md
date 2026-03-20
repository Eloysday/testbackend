# 数据查询接口（query_public）

## 基本信息
- 方法：`POST`
- 路径：`/api/v1/data/query_public`
- 完整示例：`http://192.168.32.64/api/v1/data/query_public`
- 鉴权：无需登录态（内网调用配合 Nginx 白名单）
- `tenant_id`：可选 query 参数，不传则按全量（仍过滤 `status != DELETE`）

## 请求参数

### Query 参数
- `tenant_id`（可选）：组织 ID

### Body（JSON，可为空）
- `current`：页码，从 1 开始，默认 `1`
- `size`：每页条数，默认 `5000`，最大 `5000`
- `task_id_query`：任务外部 ID 列表（对应 `out_task_id`，OR 关系，优先级最高）
- `keyword_query`：关键字，模糊匹配 `task.name` 或 `task.en_name`（仅在 `task_id_query` 为空时生效）
- `time_range_query`：时间范围 `[start, end]`。传日期时间时必须使用带时区的 ISO 8601 格式，推荐 `2026-03-19T09:21:40.000Z`；传整天范围时可使用 `YYYY-MM-DD`；可只传开始或截止
- `urdf_evaluation`：URDF 条件列表（外层 OR，单项内 `urdf_type_query` 是 AND）
- `arm_type_query`：臂类型列表（`single` / `dual`）
- `scene_type_query`：场景类型列表
- `task_type_query`：任务类型列表（`PRO` / `GO`）
- `evaluate_status_query`：评估结果列表（`PASS` / `FAIL` / `UNKNOW`）

### `urdf_evaluation` 子结构
- `urdf_type_query`: URDF类型数组，可选 `acone`、`realman`、`galaxea`、`franka`
- `passed`: `true` 表示上述 URDF 字段必须为 `PASS`；`false` 表示非 `PASS`

说明：
- Body 允许为空，等价于默认查询第一页（`current=1,size=5000`）。
- `time_range_query` 建议统一传带时区时间；如果传纯日期，则按业务日期处理。
- 当 `task_type_query` 包含 `PRO` 时，会兼容老数据：匹配 `task_type=PRO` 或字段不存在/为空。
- 过滤优先级：`task_id_query` 有值时，忽略 `keyword_query`。
- `keyword_query` 保护：
  - 最少 2 个字符，否则返回 `400`
  - 关键字命中的任务最多取前 `2000` 条（防止超大 `IN`）

## 分页规则
- 接口返回 `summary.total_records` 为“符合过滤条件的总记录数”。
- `data_items` 为当前页数据。
- 每页最大 `5000`，超出会被服务端限制为 `5000`。

## 请求示例

### 1）空条件（默认第一页）
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public" \
  -H "Content-Type: application/json" \
  -d '{}'
```

### 2）按任务+分页查询（task_id_query 优先）
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public" \
  -H "Content-Type: application/json" \
  -d '{
    "current": 1,
    "size": 500,
    "task_id_query": ["20260303O043", "20260313O056Aa"]
  }'
```

### 3）按关键字查询任务名（仅在 task_id_query 为空时生效）
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public" \
  -H "Content-Type: application/json" \
  -d '{
    "current": 1,
    "size": 500,
    "keyword_query": "Put_the_items"
  }'
```

### 4）按租户+时间范围查询
```bash
curl -X POST "http://192.168.32.64/api/v1/data/query_public?tenant_id=67b6f8d3f9d5f2c0e8a1b123" \
  -H "Content-Type: application/json" \
  -d '{
    "current": 2,
    "size": 1000,
    "time_range_query": ["2026-03-19T09:21:40.000Z", "2026-03-19T10:21:40.000Z"]
  }'
```

## 返回结构
```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "metadata": {
      "generated_at": "2026-03-19T10:00:00+00:00",
      "query_params": {},
      "api_version": "1.0.0"
    },
    "summary": {
      "total_records": 12345,
      "evaluate_distribution": {"PASS": 10000, "FAIL": 2000, "UNKNOW": 345},
      "urdf_distribution": {"acone": 9000, "realman": 8800, "galaxea": 5000, "franka": 0},
      "arm_distribution": {"dual": 11000, "single": 1345},
      "time_range": ["2026-03-01T00:00:00+00:00", "2026-03-10T23:59:59+00:00"]
    },
    "data_items": [
      {
        "data_id": "67d91d2f3b8c5f7c2a123456",
        "session_path": "all_raw_data/20260310/task_xxx/background/multi_session_20260310/session_000001",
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
    ]
  }
}
```

返回字段说明：
- `metadata.generated_at`：服务端生成响应时间（UTC）
- `metadata.query_params`：服务端实际生效的查询参数（含最终 `current/size`）
- `summary.total_records`：符合条件的总记录数（非当前页条数）
- `summary.evaluate_distribution`：当前页数据评估分布
- `summary.urdf_distribution`：当前页中各 URDF=`PASS` 的计数
- `summary.arm_distribution`：当前页臂类型分布
- `summary.time_range`：当前页 `created_at` 范围
- `data_items[].collect_at`：业务采集时间（UTC）
- `data_items[].quality_info`：该条数据的质量评估详情
- `data_items[].quality_info.baseline0_version`：即时评估版本号
- `data_items[].quality_info.baseline1_version`：离线评估版本号

## 错误码说明
- `400`：业务参数错误（例如 `keyword_query` 少于 2 个字符）
- `422`：请求参数校验失败（例如 body 不是合法 JSON）
- `500`：服务内部异常
