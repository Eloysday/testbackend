# 离线评估相关接口文档

## 1. 评估调度调用接口（由定时任务调用），平台调评估机器

**用途**：定时任务会将待评估数据的 `session_path` 分发到多个评估服务地址，按地址数量自动分组调用。

**请求**
- 方法：`POST`
- Content-Type：`application/json`
- 请求体：

```json
{
  "session_paths": [
    "all_raw_data/20260310/task_xxx/background_01/multi_session_20260310/session_000001",
    "all_raw_data/20260310/task_xxx/background_01/multi_session_20260310/session_000002"
  ]
}
```

**字段说明**
- `session_paths`: `string[]`，需要评估的数据路径列表

**响应**
- 由评估服务自定义，建议返回 `200` 表示接收成功。

**调度规则**
- 调度地址通过环境变量 `EVALUATE_DISPATCH_URLS` 配置（英文逗号分隔多个地址）。
- 每次调度的最大数量：`evaluate_per_machine_per_hour * URL数量`。 暂定每台机器每小时上限400条
- **查询范围限定为当天数据（UTC 日范围）**。
- 数据条件：
  - `status != DELETE`
  - `upload_tos = True`
  - `urdf_acone` 为空或不存在

---

## 2. 更新评估结果接口（update_evaluate_data）评估机器调平台

**用途**：评估服务回写评估结果到系统。

**请求**
- 方法：`PUT`
- 路径：`http://192.168.32.64/api/v1/data/evaluate`
- Content-Type：`application/json`
- 请求体：

```json
{
  "session_path": "all_raw_data/20260310/task_xxx/background_01/multi_session_20260310/session_000001",
  "evaluate_status": "PASS",
  "baseline1": "PASS",
  "baseline1_version": "v1.0.0",
  "baseline1_bad_reason": "",
  "urdf_acone": "PASS",
  "urdf_realman": "PASS",
  "urdf_galaxea": "PASS",
  "layout": "dual",
  "baseline0": "PASS",
  "baseline0_version": "v1.0.0"
}
```

**字段说明**
- `session_path`: `string`，数据唯一定位路径（必填）
- `evaluate_status`: `string`，总评估结果（PASS / FAIL / UNKNOW）
- `baseline1`: `string`，离线评估结果（PASS / FAIL / UNKNOW）
- `baseline1_version`: `string`，离线评估版本号
- `baseline1_bad_reason`: `string`，离线评估失败原因
- `urdf_acone`: `string`，URDF AcOne 评估结果（PASS / FAIL / UNKNOW）
- `urdf_realman`: `string`，URDF Realman 评估结果（PASS / FAIL / UNKNOW）
- `urdf_galaxea`: `string`，URDF Galaxea 评估结果（PASS / FAIL / UNKNOW）
- `layout`: `string`，单双臂（dual / single）
- `baseline0`: `string`，即时评估结果（PASS / FAIL / UNKNOW）
- `baseline0_version`: `string`，即时评估版本号

**响应**
- 成功：返回更新后的 Data 记录
- 失败：返回错误信息
