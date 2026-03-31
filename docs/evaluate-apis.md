# 离线评估相关接口文档

## 当前生效逻辑

当前离线评估分发已切换为“评估端主动拉取”模式。

- 平台侧定时推送任务代码仍保留，但调度器中已注释停用
- 评估机处理完一批数据后，应主动再次请求领取下一批
- 不再按日期和任务分组，直接按时间顺序领取
- 单次最多返回 `500` 条
- 同一次返回的数据，`session_path` 的第二段日期必须一致
- 多台评估机并发领取时，平台会先占用再返回，避免重复领取
- 同一个 `task_id` 会尽量继续分配给同一台评估机处理

### 领取范围

主动拉取接口当前会从以下数据中挑选待处理记录：

- `status != DELETE`
- `session_path` 以 `all_raw_data/` 开头
- `upload_tos = True`
- `task_type` 为空 / `null` / 空字符串 / `PRO`
- `created_at >= 2026-03-20 00:00:00 UTC`
- `baseline1` 不存在 / `null` / 空字符串

当前主动拉取接口暂不返回 `task_type = GO` 的数据。

### 占用与重试规则

- 每次成功领取后，平台会把这批数据标记为 `CLAIMED`
- 单条数据领取租约时长固定为 `1` 小时
- `1` 小时内未回传结果的记录，到期后可再次被领取
- 为避免脏数据长期堵住队头，平台会记录自动领取次数
- 排序规则为：
  - `offline_dispatch_retry_count` 升序
  - `created_at` 升序
- 单条数据自动领取次数达到 `3` 次后，将不再进入自动领取队列
- 平台会维护 `task_id -> machine_id` 的短期绑定关系，优先把同一任务继续分给原机器
- `task_id -> machine_id` 绑定租约时长固定为 `5` 小时，每次该机器再次领到该任务的新数据时会自动续期

---

## 1. 主动拉取待离线评估数据接口

**用途**：评估机主动领取一批待离线评估数据。

**请求**
- 方法：`POST`
- 路径：`/api/v1/data/evaluate_dispatch_pull`
- Content-Type：`application/json`
- 请求体：

```json
{
  "machine_id": "evaluate-node-01",
  "limit": 500
}
```

**字段说明**
- `machine_id`: `string`，评估机唯一标识，必填
- `limit`: `int`，单次领取数量上限，选填，默认 `500`，最大 `500`

**响应示例**

```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "items": [
      {
        "id": "67dfe4f2d65f9a0012345678",
        "session_path": "all_raw_data/20260310/task_xxx/background_01/multi_session_20260310/session_000001",
        "tos_bucket": "onestar-tos-vla",
        "created_at": "2026-03-31T01:20:00Z",
        "collect_at": "2026-03-31T01:18:30Z"
      }
    ],
    "count": 1,
    "lease_expire_at": "2026-03-31T02:20:00Z"
  }
}
```

**响应字段说明**
- `items`: 本次实际领取到的数据列表
- `count`: 本次实际领取数量
- `lease_expire_at`: 本批任务租约到期时间（UTC）

**接口说明**
- 接口内部会先占用再返回，避免多台评估机拿到同一批数据
- 平台会先锁定本批次的 `session_path` 第二段日期（`all_raw_data/YYYYMMDD/...` 中的 `YYYYMMDD`），后续只会继续补充同一天的数据
- 如果可领取数据不足 `limit`，则按实际数量返回
- 如果没有可领取数据，返回空列表

---

## 2. 更新评估结果接口（update_evaluate_data）

**用途**：评估服务回写评估结果到系统。

**请求**
- 方法：`PUT`
- 路径：`/api/v1/data/evaluate`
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
  "urdf_franka": "PASS",
  "layout": "dual",
  "baseline0": "PASS",
  "baseline0_version": "v1.0.0"
}
```

**字段说明**
- `session_path`: `string`，数据唯一定位路径，必填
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

**回写后的平台处理**
- 将本条数据的离线评估结果写回 `Data`
- 将该条数据的主动领取状态标记为 `DONE`
- 清空当前租约相关字段，避免重复占用

**响应**
- 成功：返回更新后的 `Data` 记录
- 失败：返回错误信息

---

## 3. 旧的定时推送逻辑说明

原先平台存在“由定时任务主动推送 session_paths 到评估机”的逻辑，代码仍在：

- `app/core/evaluate_dispatch.py`

但当前调度器中已注释停用，不再作为实际生产分发入口。
