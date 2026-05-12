# 线下交付任务处理方案

## 1. 功能目标

线下交付用于为指定客户手工创建一笔“无账号关联”的数据交付订单，整体流程分为 4 步：

1. 录入客户信息并选择本次交付任务
2. 选择历史线下订单作为去重比对范围
3. 按 `session_path` 执行去重与结果检查
4. 生成线下交付订单与下载地址

本功能虽然可参考现有 `delivery` 的交付链路，但业务语义独立，建议新增 `offline_delivery` 相关模型与接口，不直接混用现有线上交付主流程。

## 2. 核心业务口径

### 2.1 任务选择口径

页面选择对象是“任务”：

- 仅展示当前登录账号所属组织下 `current_evaluate_pass_data_count > 0` 的任务
- 库存数量取任务的 `current_evaluate_pass_data_count`
- 分页返回，默认每页 10 条
- 支持按任务 ID、任务名称、场景类型搜索
- 每个任务允许填写“本次交付数量”，且不能超过库存数量

### 2.2 去重口径

本功能改为与线上 `delivery` 保持一致，按 `session_path` 去重，不按 `task_id` 整任务去重。

含义如下：

- 如果本次选中的某个任务下，某个 `session_path` 已经在所选历史线下订单中交付过
- 则该 `session_path` 视为重复数据，本次过滤
- 同一任务下未交付过的其他 `session_path` 仍可继续交付

也就是说，去重判定粒度是“任务下某个 `session_path` 是否交付过”，不是“整个任务是否交付过”。

### 2.3 术语说明

- `task_id`：任务主键，用于标识一条任务记录
- `out_task_id`：任务对外交付或外部系统使用的任务编号
- `session_path`：一条具体会话数据在存储中的目录路径，代表一次具体采集 session 的整包数据

在现有线上 `delivery` 中：

- 任务用于组织候选交付数据
- 实际交付明细按 `session_path` 记录
- 去重判断也是基于 `session_path` 是否已交付

### 2.4 统计口径

为保证页面统计关系成立，过滤数量按“本次计划交付数量”统计，统计对象为本次候选交付的 `session_path` 数量。

定义如下：

- `planned_total_count`：第 1 步填写的本次计划交付总量
- `filtered_count`：命中历史重复 `session_path` 后，被系统过滤的数据条数
- `valid_total_count`：去重后最终允许交付的 `session_path` 数量

约束关系：

- `filtered_count + valid_total_count = planned_total_count`

说明：

- 页面上虽然按任务填写本次交付数量
- 但后端实际会从任务下选择具体 `session_path` 作为候选交付数据
- 结果统计必须按候选 `session_path` 的去重结果计算

## 3. 四步任务处理方案

### 3.1 第一步：录入信息与选择交付数据

客户信息字段：

- `company`：必填
- `mobile`：必填
- `email`：选填

任务列表查询规则：

- 限定当前用户 `tenant_id`
- 仅返回 `current_evaluate_pass_data_count > 0` 的任务
- 返回字段至少包含：
  - `task_id`
  - `out_task_id`
  - `name`
  - `scene_name`
  - `current_evaluate_pass_data_count`

提交内容：

- 客户信息
- 选中的任务列表
- 每个任务对应的本次计划交付数量

后端校验：

- 必须至少选择 1 个任务
- 每个任务交付数量必须大于 0
- 每个任务交付数量不能超过该任务库存
- 本次计划交付总量为所选任务交付数量之和

### 3.2 第二步：选择去重对象

系统根据第一步录入的 `company + mobile` 自动检索历史线下交付订单，作为默认去重比对范围。

历史订单检索规则：

- 限定当前用户 `tenant_id`
- 仅查询有效状态的历史线下交付订单
- 默认匹配条件：
  - `company` 精确匹配，或
  - `mobile` 精确匹配

支持手动筛选条件：

- 订单编号
- 公司名称
- 手机号/联系电话
- 操作人/创建人

列表展示字段：

- 订单编号
- 公司名称
- 联系电话
- 包含数据/任务名称
- 交付时间
- 交付数量
- 操作人

本步骤的业务含义：

- 不是重新选择本次交付任务
- 而是选择“哪些历史订单参与本次 `session_path` 去重判定”

### 3.3 第三步：数据去重与检查

本步骤按 `session_path` 执行去重。

处理流程：

1. 汇总第一步选中的所有任务及其计划交付数量
2. 根据每个任务的 `out_task_id` 查询可交付候选 `session_path`
3. 每个任务仅截取满足本次计划交付数量的候选数据
4. 取出第二步勾选的历史线下订单下已交付过的 `session_path`
5. 将本次候选 `session_path` 与历史已交付 `session_path` 集合比对
6. 命中的 `session_path` 过滤，未命中的 `session_path` 保留，进入最终交付清单

判定规则：

- 历史订单中存在相同 `session_path`，则该条数据直接判重
- 判重后该 `session_path` 计入 `filtered_count`
- 未判重的 `session_path` 计入 `valid_total_count`

页面展示信息：

- 交付目标客户
- 本次计划交付总量
- 选定对比历史订单数
- 去重后可交付数量
- 去重过滤数量

### 3.4 第四步：生成下载地址

去重完成后，系统生成一笔线下交付订单，并产出下载地址。

返回内容至少包括：

- 线下交付订单基础信息
- 本次计划交付总量
- 去重过滤数量
- 最终有效交付数量
- 总包下载地址 `download_url`
- 按任务拆分的压缩包明细 `zip_packages`

下载生成方案：

- 为兼容第 4 步页面当前“单链接展示 + 直接下载 + 复制链接”的交互形式，主返回一个总包下载地址 `download_url`
- 同时后端保留按任务拆分的 zip 结果明细 `zip_packages`
- `zip_packages` 仅作为结果留痕与后续扩展使用，不作为当前第 4 步页面主展示入口

后端处理建议：

1. 第 3 步去重完成后，先落库最终有效的 `session_path` 明细
2. 调用与线上一致的打包能力，按任务生成多个 zip 包
3. 在多个任务 zip 包基础上，再生成 1 个总压缩包
4. `download_url` 指向总压缩包下载地址
5. `zip_packages` 保留每个任务 zip 的文件名、任务名、下载链接、数据条数、文件数等信息

完成页展示内容：

- 数据去重完成
- 成功生成线下交付订单
- 系统过滤重复数据数量
- 最终有效交付数据数量
- 总包下载链接或直接下载入口

## 4. 数据模型建议

建议新增两张集合：

- `offline_delivery`：线下交付主表
- `offline_delivery_record`：线下交付明细表

### 4.1 offline_delivery

建议字段精简如下：

- `order_id`：线下交付订单编号
- `tenant_id`：组织 ID
- `company`：客户公司名称
- `mobile`：客户手机号/联系电话
- `email`：客户邮箱
- `planned_total_count`：本次计划交付总量
- `filtered_count`：去重过滤数量
- `valid_total_count`：最终有效交付数量
- `history_order_ids`：参与去重比对的历史订单 ID 列表
- `download_url`：总包下载地址
- `delivery_result`：下载结果明细，至少包含 `zip_packages`
- `status`：订单状态
- `created_by`：创建人
- `created_at`
- `updated_at`

线下交付订单编号生成规则：

- 格式：`FD + 北京时间 %Y%m%d%H%M%S + 4位随机串`
- 示例：`FD202605081532457A3K`

### 4.2 offline_delivery_record

该表用于记录本次交付中每个实际交付数据项，建议字段如下：

- `offline_delivery_id`
- `order_id`
- `tenant_id`
- `task_id`
- `out_task_id`
- `task_name`
- `scene_name`
- `session_path`
- `status`
- `created_at`

说明：

- 由于本次口径改为按 `session_path` 去重
- 明细表应记录到 `session_path` 级
- 这样才能与线上 `delivery_record` 口径一致，并支持后续重复判定

## 5. 接口处理建议

### 5.1 第一步任务列表接口

用途：

- 返回可用于线下交付的任务列表

筛选条件：

- `tenant_id`
- `current_evaluate_pass_data_count > 0`
- 关键字搜索
- 分页

### 5.2 第二步历史订单检索接口

用途：

- 返回可参与去重的历史线下订单列表

筛选条件：

- `tenant_id`
- `company`
- `mobile`
- `order_id`
- `created_by`
- 分页

### 5.3 第三步去重预检查接口

用途：

- 基于本次选择任务和历史订单，返回 `session_path` 级去重结果预览

返回内容：

- 重复数据统计
- 保留数据统计
- `planned_total_count`
- `filtered_count`
- `valid_total_count`

### 5.4 第四步创建线下交付订单接口

用途：

- 正式创建线下交付订单
- 生成总包下载地址
- 附带按任务拆分的 `zip_packages` 明细
- 保存 `session_path` 级处理结果

## 6. 改动前后逻辑说明

改动前文档逻辑：

- 需求描述较粗
- 没有把页面步骤与后端处理流程对齐
- 去重和统计口径没有拆开说明，容易产生歧义

改动后文档逻辑：

- 明确 4 步页面对应的后端职责
- 明确按 `session_path` 做去重
- 明确过滤数量按候选交付数据条数统计
- 明确主表与 `session_path` 级明细表设计

## 7. 最终结论

本方案满足以下要求：

- 与页面 4 步交互一致
- 去重逻辑明确为按 `session_path` 去重
- 统计逻辑自洽，满足 `filtered_count + valid_total_count = planned_total_count`
- 数据模型保持精简，不引入冗余字段

后续如果开始实现接口与模型，需要注意一点：

- 现有 `delivery` 已经是 `session_path` 级交付记录
- 本次线下交付改为与线上一致的 `session_path` 去重
- 后续实现时可以参考现有 `delivery_record` 的处理方式，但仍建议保留独立的 `offline_delivery` 业务模型