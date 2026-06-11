# 设备管理模块三表关联关系文档

## 一、表结构总览


| 表名           | 模型类      | 说明                | 核心字段                                   |
| -------------- | ----------- | ------------------- | ------------------------------------------ |
| `accessory`    | Accessory   | 配件表（相机/夹爪） | accessory_name, accessory_type             |
| `device_model` | DeviceModel | 设备型号表          | model_name, type_name, accessory_ids, urdf |
| `device`       | Device      | 设备表              | sn, model_name, tenant_id                  |

---

## 二、表结构详细说明

### 2.1 Accessory（配件表）

**用途**：存储相机和夹爪配件的详细规格信息

**字段结构**：


| 字段名                 | 类型     | 必填 | 说明                          |
| ---------------------- | -------- | ---- | ----------------------------- |
| `_id`                  | ObjectId | 是   | 主键                          |
| `accessory_name`       | string   | 是   | 配件名称（同类型唯一）        |
| `accessory_type`       | string   | 是   | 类型：camera/gripper          |
| `res_horizontal`       | int      | 否   | 相机水平分辨率                |
| `res_vertical`         | int      | 否   | 相机垂直分辨率                |
| `frame_rate`           | int      | 否   | 相机帧率                      |
| `fov_d`                | float    | 否   | 对角视场角                    |
| `fov_v`                | float    | 否   | 垂直视场角                    |
| `fov_h`                | float    | 否   | 水平视场角                    |
| `gripper_type`         | string   | 否   | 夹爪类型                      |
| `gripper_length`       | float    | 否   | 夹爪长度                      |
| `open_min`             | float    | 否   | 最小开合度                    |
| `open_max`             | float    | 否   | 最大开合度                    |
| `visual_sample_freq`   | int      | 否   | 视觉采样频率                  |
| `visual_resolution`    | int      | 否   | 视觉分辨率                    |
| `visual_precision`     | float    | 否   | 视觉精度                      |
| `pressure_sample_freq` | int      | 否   | 压力采样频率                  |
| `pressure_array_row`   | int      | 否   | 压力阵列行数                  |
| `pressure_array_col`   | int      | 否   | 压力阵列列数                  |
| `remark`               | string   | 否   | 备注                          |
| `create_time`          | datetime | 是   | 创建时间                      |
| `status`               | string   | 是   | 状态：NORMAL/DELETE（软删除） |

**索引**：无特殊索引

---

### 2.2 DeviceModel（设备型号表）

**用途**：存储设备型号的配置信息，关联配件和URDF配置

**字段结构**：


| 字段名           | 类型       | 必填 | 说明                                                                      |
| ---------------- | ---------- | ---- | ------------------------------------------------------------------------- |
| `_id`            | ObjectId   | 是   | 主键                                                                      |
| `model_name`     | string     | 是   | 型号名称                                                                  |
| `type_name`      | string     | 是   | 设备类型（如 FastUMI Pro）                                                |
| `accessory_ids`  | ObjectId[] | 是   | 关联配件ID列表（最多2个）                                                 |
| `urdf`           | Dict       | 否   | URDF配置：`{gripper_id: {robot_type: {x, y, z}}}`，Touch设备为空对象 `{}` |
| `ram_spec`       | string     | 否   | 内存规格                                                                  |
| `cpu_spec`       | string     | 否   | CPU规格                                                                   |
| `disk_spec`      | string     | 否   | 存储规格                                                                  |
| `mainboard_info` | string     | 否   | 主板信息                                                                  |
| `remark`         | string     | 否   | 备注                                                                      |
| `create_time`    | datetime   | 是   | 创建时间                                                                  |
| `update_time`    | datetime   | 是   | 更新时间                                                                  |
| `status`         | string     | 是   | 状态：NORMAL/DELETE（软删除）                                             |

**索引**：

- 复合唯一索引：`(model_name, status)` - 软删除后允许同名

**URDF配置结构说明**：

```python
urdf = {
    "gripper_id_1": {
        "ac-one": {"x": 0.0, "y": 0.0, "z": 0.0},
        "realman": {"x": 0.0, "y": 0.0, "z": 0.0},
        "franka": {"x": 0.0, "y": 0.0, "z": 0.0},
        "galaxea": {"x": 0.0, "y": 0.0, "z": 0.0},
    },
    "gripper_id_2": {
        "ac-one": {"x": 0.0, "y": 0.0, "z": 0.0},
        "realman": {"x": 0.0, "y": 0.0, "z": 0.0},
        "franka": {"x": 0.0, "y": 0.0, "z": 0.0},
        "galaxea": {"x": 0.0, "y": 0.0, "z": 0.0},
    }
}
```

---

### 2.3 Device（设备表）

**用途**：存储物理设备的基本信息和状态

**字段结构**：


| 字段名                | 类型     | 必填 | 说明                      |
| --------------------- | -------- | ---- | ------------------------- |
| `_id`                 | ObjectId | 是   | 主键                      |
| `tenant_id`           | string   | 是   | 租户ID（数据隔离）        |
| `sn`                  | string   | 是   | 设备序列号（全局唯一）    |
| `device_name`         | string   | 否   | 设备名称                  |
| `model_name`          | string   | 否   | 关联设备型号名称          |
| `camera_sdk_version`  | string   | 否   | 相机SDK版本               |
| `pc_software_version` | string   | 否   | PC软件版本                |
| `status`              | string   | 是   | 状态：NORMAL/SCRAP/DELETE |
| `scrap_reason`        | string   | 否   | 报废原因                  |
| `remark`              | string   | 否   | 备注                      |
| `create_time`         | datetime | 是   | 创建时间                  |
| `update_time`         | datetime | 是   | 更新时间                  |

**索引**：

- 唯一索引：`sn` - 设备序列号全局唯一
- 普通索引：`tenant_id`, `model_name`, `status`

---

## 三、表关联关系图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              关联关系总览                                   │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   ┌─────────────┐        一对多         ┌───────────────┐                  │
│   │  Accessory  │◄─────────────────────│ DeviceModel   │                  │
│   │   (配件表)  │   accessory_ids[]    │  (设备型号表)  │                  │
│   └─────────────┘                      └───────┬───────┘                  │
│                                                 │                          │
│                                                 │ 1:N                       │
│                                                 │                          │
│                                                 ▼                          │
│   ┌──────────────────────────────────────────────────────────────────┐     │
│   │                        Device                                   │     │
│   │                      (设备表)                                    │     │
│   │   tenant_id + sn → 唯一标识设备                                  │     │
│   │   model_name → 关联型号                                          │     │
│   └──────────────────────────────────────────────────────────────────┘     │
│                                                                             │
│   URDF配置已内嵌到 DeviceModel.urdf 字段（Dict类型）                          │
│   结构：{gripper_id: {robot_type: {x, y, z}}}                               │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 关联关系矩阵


| 关系 | 主表        | 从表        | 关联字段                                     | 约束               |
| ---- | ----------- | ----------- | -------------------------------------------- | ------------------ |
| 1:N  | Accessory   | DeviceModel | Accessory._id → DeviceModel.accessory_ids[] | 配件删除前检查引用 |
| 1:N  | DeviceModel | Device      | DeviceModel.model_name → Device.model_name  | 型号删除前检查引用 |

---

## 四、CURD操作与关联处理

### 4.1 Accessory（配件）CURD


| 操作       | 关联检查            | 说明                           |
| ---------- | ------------------- | ------------------------------ |
| **Create** | 无                  | 检查同类型配件名称是否重复     |
| **Read**   | 查询引用            | 查询哪些设备型号引用了该配件   |
| **Update** | 无                  | 检查新名称是否与同类型配件重复 |
| **Delete** | ✅ 检查 DeviceModel | 若被引用则拒绝删除             |

**删除校验逻辑**：

```python
# accessory_service.py:delete_accessory
related_models = await DeviceModel.find(
    {"accessory_ids": accessory_id, "status": "NORMAL"}
).to_list()

if related_models:
    return {"success": False, "detail": "该配件已被引用，无法删除"}
```

---

### 4.2 DeviceModel（设备型号）CURD


| 操作       | 关联检查          | 说明                                |
| ---------- | ----------------- | ----------------------------------- |
| **Create** | ✅ 校验 Accessory | 检查 accessory_ids 中的配件是否存在 |
| **Read**   | ✅ 关联查询       | 查询配件详情、URDF配置、关联设备    |
| **Update** | ✅ 校验 Accessory | 校验新配件ID；同步更新关联的Device  |
| **Delete** | ✅ 检查 Device    | 若被设备引用则拒绝删除（软删除）    |

**创建时配件校验**：

```python
# device_model_service.py:create_device_model
if data.accessory_ids:
    for acc_id in data.accessory_ids:
        acc = await Accessory.find_one({"_id": acc_id, "status": "NORMAL"})
        if not acc:
            raise HTTPException(detail=f"配件ID '{acc_id}' 不存在")
```

**更新时级联更新**：

```python
# 型号名称变更时同步更新 Device
if name_changed:
    await Device.find({"model_name": old_model_name}).update_many(
        {"$set": {"model_name": new_model_name}}
    )
```

**URDF配置处理**：

- URDF配置存储在 `DeviceModel.urdf` 字段中
- 创建/更新时直接更新该字段
- 不再需要独立的 `UrdfOffsetConfig` 表

---

### 4.3 Device（设备）CURD


| 操作       | 关联检查            | 说明                               |
| ---------- | ------------------- | ---------------------------------- |
| **Create** | ✅ 校验 DeviceModel | 检查 model_name 对应的型号是否存在 |
| **Read**   | ✅ 关联查询         | 查询型号对应的 type_name           |
| **Update** | ✅ 校验 DeviceModel | 修改型号时检查新型号是否存在       |
| **Delete** | 无                  | 软删除，设置 status=DELETE         |

**创建设备时型号校验**：

```python
# device_service.py:create_device
device_model = await DeviceModel.find_one({"model_name": data.model_name, "status": "NORMAL"})
if not device_model:
    raise HTTPException(detail=f"设备型号 '{data.model_name}' 不存在")
```

---

## 五、数据一致性保障

### 5.1 约束机制


| 保障类型       | 实现方式        | 作用                                       |
| -------------- | --------------- | ------------------------------------------ |
| **唯一性约束** | MongoDB唯一索引 | sn 全局唯一；(model_name, status) 复合唯一 |
| **引用完整性** | 业务层校验      | 删除配件/型号前检查是否被引用              |
| **级联更新**   | 业务层触发      | 型号名称变更时同步更新关联表               |
| **软删除**     | status字段标记  | 保留历史数据，支持恢复                     |

### 5.2 外键替代方案

由于MongoDB无原生外键，通过以下方式保证一致性：

```
┌─────────────────────────────────────────────────────────────────┐
│                    数据一致性保障流程                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  1. 创建 DeviceModel                                            │
│     └─→ 校验 accessory_ids 中的每个ID是否存在于 Accessory        │
│                                                                 │
│  2. 删除 Accessory                                              │
│     └─→ 查询 DeviceModel.accessory_ids 是否包含该配件ID          │
│         ├─→ 有引用 → 拒绝删除                                   │
│         └─→ 无引用 → 允许软删除                                 │
│                                                                 │
│  3. 删除 DeviceModel                                            │
│     └─→ 查询 Device.model_name 是否等于该型号                    │
│         ├─→ 有引用 → 拒绝删除                                   │
│         └─→ 无引用 → 允许软删除                                 │
│                                                                 │
│  4. 更新 DeviceModel.model_name                                 │
│     └─→ 级联更新 Device.model_name                              │
│                                                                 │
│  5. URDF配置                                                    │
│     └─→ 直接存储在 DeviceModel.urdf 字段中                       │
│     └─→ 不需要独立的 URDF 表                                    │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 六、典型业务场景

### 6.1 创建设备流程

```
1. 用户选择设备型号 → 校验型号存在
        ↓
2. 填写设备SN → 校验SN唯一
        ↓
3. 自动关联型号的 type_name
        ↓
4. 保存设备记录
```

### 6.2 删除配件流程

```
1. 用户请求删除配件
        ↓
2. 查询是否有 DeviceModel 引用该配件
        ↓
3. 有引用 → 返回引用列表，拒绝删除
   无引用 → 设置 status=DELETE
```

### 6.3 更新设备型号名称

```
1. 用户修改型号名称
        ↓
2. 校验新名称是否重复
        ↓
3. 更新 DeviceModel.model_name
        ↓
4. 级联更新 Device.model_name
```

### 6.4 URDF配置管理

```
1. 创建/更新设备型号时
        ↓
2. 用户填写 URDF 偏移配置
        ↓
3. 构建结构：{gripper_id: {robot_type: {x, y, z}}}
        ↓
4. 直接存储到 DeviceModel.urdf 字段
        ↓
5. Touch设备：urdf = {}
```

---

## 七、索引优化建议


| 表名           | 建议索引                                   | 用途             |
| -------------- | ------------------------------------------ | ---------------- |
| `accessory`    | `(accessory_type, accessory_name, status)` | 快速查重         |
| `device_model` | `(model_name, status)`                     | 已存在，唯一索引 |
| `device_model` | `(type_name, status)`                      | 按类型筛选       |
| `device`       | `(tenant_id, status)`                      | 租户隔离查询     |
| `device`       | `(model_name, status)`                     | 按型号统计       |

---

## 八、ER图（Mermaid格式）

```mermaid
 erDiagram
    ACCESSORY ||--o{ DEVICE_MODEL : "accessory_ids[]"
    DEVICE_MODEL ||--o{ DEVICE : "model_name"

    ACCESSORY {
        ObjectId _id PK
        string accessory_name
        string accessory_type
        int res_horizontal
        int res_vertical
        int frame_rate
        float fov_d
        float fov_v
        float fov_h
        string gripper_type
        float gripper_length
        float open_min
        float open_max
        int visual_sample_freq
        int visual_resolution
        float visual_precision
        int pressure_sample_freq
        int pressure_array_row
        int pressure_array_col
        string remark
        datetime create_time
        string status
    }

    DEVICE_MODEL {
        ObjectId _id PK
        string model_name
        string type_name
        ObjectId[] accessory_ids
        Dict urdf "URDF配置: {gripper_id: {robot_type: {x,y,z}}}"
        string ram_spec
        string cpu_spec
        string disk_spec
        string mainboard_info
        string remark
        datetime create_time
        datetime update_time
        string status
    }

    DEVICE {
        ObjectId _id PK
        string tenant_id
        string sn UK
        string device_name
        string model_name
        string camera_sdk_version
        string pc_software_version
        string status
        string scrap_reason
        string remark
        datetime create_time
        datetime update_time
    }
```

---

## 九、架构变更说明

### 变更前（四表架构）

- `accessory` - 配件表
- `device_model` - 设备型号表
- `urdf_offset_config` - URDF偏移配置表（独立）
- `device` - 设备表

### 变更后（三表架构）

- `accessory` - 配件表
- `device_model` - 设备型号表（内嵌URDF配置）
- `device` - 设备表

### 变更原因

- URDF配置数据量小，无需独立表
- 减少表关联查询，提升性能
- 简化数据模型，降低维护成本
- URDF配置与型号强相关，内嵌更合理

### 数据迁移建议

```python
# 如果需要从旧架构迁移到新架构
# 1. 读取 urdf_offset_config 表数据
# 2. 按型号分组，构建 urdf 字典
# 3. 更新 device_model.urdf 字段
# 4. 删除 urdf_offset_config 表
```
