# 线下交付预估总价计算规则

## 1. 目标

在线下交付订单创建完成后，系统需要基于最终筛选出的有效数据计算并落库以下字段，供详情页、列表页直接展示：

- `valid_total_count`：最终有效数据条数
- `estimated_total_amount`：预计总金额

其中，`estimated_total_amount` 作为订单创建时的业务快照写入 `offline_delivery` 集合，前端列表直接读取，不再重复实时计算。

---

## 2. 计价规则

### 2.1 变量定义

- `t`：单条数据时长（秒）
- `N`：条数 / 数量
- `K`：臂型系数
- `G`：手续费折算流量（GB）
- `P`：按时长算出的基础单价

### 2.2 臂型系数 K

- 单臂：`K = 1`
- 双臂：`K = 1.8`

### 2.3 基础单价 P

按单条数据时长 `t` 分段计算：

- `t <= 10` 时，`P = 0.66`
- `10 < t <= 30` 时，`P = 0.78`
- `30 < t <= 50` 时，`P = 0.99`
- `t > 50` 时，`P = 0.99 + ceil((t - 50) / 20) * 0.21`

说明：

- 大于 50 秒后，按每超出 20 秒增加 `0.21`
- 为避免区间遗漏，建议使用向上取整逻辑 `ceil`

### 2.4 分项公式

1. 数据总价

`数据总价 = P × N × K`

2. 流量手续费

`手续费 = G × 1`

其中：

- 每条有效数据按 `0.1G` 计
- 即 `G = valid_total_count × 0.1`

3. 最终总价

`总价 = 数据总价 + 手续费`

合并后：

`总价 = P × N × K + G`

### 2.5 金额精度

- 计算结果保留 `2` 位小数

---

## 3. 后端数据口径

### 3.1 `valid_total_count`

定义：

- 订单创建过程中，经过历史订单去重后，最终实际选中的有效 `session_path` 数量

口径：

- 不是用户输入的 `planned_total_count`
- 不是任务库存总量
- 是最终进入本次订单的有效数据条数

### 3.2 `estimated_total_amount`

定义：

- 本次线下交付订单的预计总金额

核心原则：

- 必须由后端统一计算
- 必须在订单创建时落库
- 必须作为订单快照保存

原因：

- 前后端口径统一
- 列表页直接展示无需重复计算
- 后续公式调整时，历史订单不受影响

---

## 4. 为什么不能只用订单总秒数直接算金额

不能简单用：

`订单总时长 -> 套一个总公式 -> estimated_total_amount`

原因如下：

1. 单价 `P` 是按“单条数据时长 t”分段计算，不是按订单总时长分段计算
2. 订单中可能同时包含单臂任务和双臂任务，`K` 不一定唯一
3. 因此金额必须按“有效数据逐条”或按“同价分组”计算后再汇总

结论：

- 但它只能作为展示字段和辅助指标
- `estimated_total_amount` 的正确口径必须基于逐条数据计算

---

## 5. 推荐计算逻辑

### 5.1 订单创建阶段

在线下交付 `create` 流程中：

1. 根据任务和历史订单去重逻辑，得到最终有效 `session_path`
2. 将这些有效数据写入 `offline_delivery_record`
3. 同时统计：
   - `valid_total_count`
   - `estimated_total_amount`
4. 将结果写入 `offline_delivery`

### 5.2 金额计算口径

建议以“最终有效数据”为粒度计算：

1. 在 `data` 集合中筛出最终有效 `session_path`
2. 关联对应任务信息，拿到 `task.arm_count`
3. 对每条有效数据读取：
   - `duration`
   - `task_id`
   - `out_task_id`
   - `session_path`
4. 根据单条 `duration` 计算该条数据的基础单价 `P`
5. 根据任务 `arm_count` 得到系数 `K`
6. 逐条计算每条数据金额：

`item_amount = P(duration) × K`

7. 对所有有效数据金额求和，得到 `数据总价`
8. 再加上流量手续费 `G`
9. 最终结果保留 2 位小数

### 5.3 关于 `N`

虽然公式里写的是：

`数据总价 = P × N × K`

但在系统实现中，如果订单内数据时长不完全一致，则应转换为逐条求和：

`数据总价 = sum(P_i × K_i)`

这比先聚合总秒数再统一套公式更严谨，不会造成计价错误。

---

## 6. MongoDB 聚合建议

本项目要求统计类逻辑尽量下推数据库，因此建议在 `data` 集合上使用聚合管道完成核心统计。

### 6.1 `estimated_total_amount`

用途：

- 计算订单预计总金额

建议逻辑：

1. `$match` 最终有效 `session_path`
2. `$lookup` 关联 `task` 集合获取 `arm_count`
3. `$project` 生成单条数据所需字段：
   - `duration`
   - `arm_count`
   - 分段单价 `P`
   - 臂型系数 `K`
   - 单条金额 `item_amount`
4. `$group` 汇总：
   - `valid_total_count`
   - 中间金额计算结果
5. 再叠加流量手续费 `G`

说明：

- `G` 直接按 `valid_total_count × 0.1` 计算
- 最终写入 `estimated_total_amount`

---

## 7. 字段改造建议

### 7.1 `offline_delivery` 主表新增字段

建议新增：

- `estimated_total_amount: float`

### 7.2 返回结构补充字段

以下接口建议返回新增字段：

- 线下交付创建接口
- 线下交付详情接口
- 线下交付列表接口
- 历史订单列表接口（如前端需要展示）

至少补充：

- `estimated_total_amount`

---

## 8. 改造范围建议

建议修改以下模块：

- `app/models/offline_delivery.py`
  - 增加订单级总秒数和预计金额字段

- `app/schemas/offline_delivery_schema.py`
  - 补充详情、列表、预览返回字段

- `app/services/data_service.py`
  - 增加基于最终有效 `session_path` 的聚合统计能力

- `app/services/offline_delivery_service.py`
  - 在订单创建阶段计算并写入
  - 在详情、列表查询中返回新字段