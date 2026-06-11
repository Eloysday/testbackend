# 设备管理模块 API 接口文档

---

## 目录

1. [配件管理 (Accessory)](#1-配件管理-accessory)
2. [设备型号管理 (DeviceModel)](#2-设备型号管理-devicemodel)
3. [设备管理 (Device)](#3-设备管理-device)

---

## 通用响应格式

```json
{
    "code": 200,
    "message": "success",
    "data": { ... }
}
```

---

## 1. 配件管理 (Accessory)

### 1.1 创建配件

| 属性 | 值 |
|------|-----|
| **方法** | POST |
| **路径** | `/api/v1/accessory/` |
| **权限** | `accessory:add` |

#### 入参

```json
{
    "accessory_name": "GRP-NP-160",
    "accessory_type": "gripper",
    "gripper_type": "非平动",
    "gripper_length": 280,
    "open_min": 40,
    "open_max": 160,
    "visual_sample_freq": 60,
    "visual_resolution": 160000,
    "visual_precision": 0.1,
    "pressure_sample_freq": 60,
    "pressure_array_row": 8,
    "pressure_array_col": 33,
    "remark": "夹爪配件备注"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| accessory_name | string | ✅ | 配件名称 |
| accessory_type | string | ✅ | 配件类型：`camera`/`gripper` |
| res_horizontal | int | - | 水平分辨率（相机专用） |
| res_vertical | int | - | 垂直分辨率（相机专用） |
| frame_rate | int | - | 帧率（相机专用） |
| fov_d | float | - | 对角视场角（相机专用） |
| fov_v | float | - | 垂直视场角（相机专用） |
| fov_h | float | - | 水平视场角（相机专用） |
| gripper_type | string | - | 夹爪类型（夹爪专用） |
| gripper_length | float | - | 夹爪长度（夹爪专用） |
| open_min | float | - | 最小开合度（夹爪专用） |
| open_max | float | - | 最大开合度（夹爪专用） |
| visual_sample_freq | int | - | 视觉采样频率（夹爪专用） |
| visual_resolution | int | - | 视觉分辨率（夹爪专用） |
| visual_precision | float | - | 视觉精度（夹爪专用） |
| pressure_sample_freq | int | - | 压力采样频率（夹爪专用） |
| pressure_array_row | int | - | 压力阵列行数（夹爪专用） |
| pressure_array_col | int | - | 压力阵列列数（夹爪专用） |
| remark | string | - | 备注 |

#### 出参

```json
{
    "code": 200,
    "message": "success",
    "data": {
        "id": "6501a7b8c9d0e1f2a3b4c5d6",
        "accessory_name": "GRP-NP-160",
        "accessory_type": "gripper",
        "gripper_type": "非平动",
        "gripper_length": 280,
        "open_min": 40,
        "open_max": 160,
        "visual_sample_freq": 60,
        "visual_resolution": 160000,
        "visual_precision": 0.1,
        "pressure_sample_freq": 60,
        "pressure_array_row": 8,
        "pressure_array_col": 33,
        "remark": "夹爪配件备注",
        "create_time": "2024-01-01T12:00:00Z",
        "related_type_names": ["Pro 全功能版", "Pro 便携版"]
    }
}
```

---

### 1.2 查询配件列表

| 属性 | 值 |
|------|-----|
| **方法** | GET |
| **路径** | `/api/v1/accessory/` |
| **权限** | `accessory:list` |

#### 入参（查询参数）

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| current | int | - | 页码，默认 1 |
| size | int | - | 每页数量，默认 20 |
| kw | string | - | 搜索关键字，模糊匹配配件名称（不区分大小写） |
| accessory_type | string | - | 配件类型筛选：`camera`/`gripper` |

#### 出参

```json
{
    "code": 200,
    "message": "success",
    "data": {
        "total": 100,
        "current": 1,
        "size": 20,
        "items": [
            {
                "id": "6501a7b8c9d0e1f2a3b4c5d6",
                "accessory_name": "GRP-NP-160",
                "accessory_type": "gripper",
                "gripper_type": "非平动",
                "gripper_length": 280,
                "open_min": 40,
                "open_max": 160,
                "create_time": "2024-01-01T12:00:00Z",
                "related_type_names": ["Pro 全功能版"]
            }
        ]
    }
}
```

---

### 1.3 更新配件

| 属性 | 值 |
|------|-----|
| **方法** | PUT |
| **路径** | `/api/v1/accessory/{id}` |
| **权限** | `accessory:update` |

#### 入参（路径参数）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 配件ID |

#### 入参（请求体）

```json
{
    "accessory_name": "GRP-NP-160-Updated",
    "accessory_type": "gripper",
    "res_horizontal": 3840,
    "res_vertical": 2160,
    "frame_rate": 60,
    "fov_d": 90.0,
    "fov_v": 60.0,
    "fov_h": 80.0,
    "gripper_type": "非平动",
    "gripper_length": 300,
    "open_min": 50,
    "open_max": 180,
    "visual_sample_freq": 60,
    "visual_resolution": 160000,
    "visual_precision": 0.1,
    "pressure_sample_freq": 60,
    "pressure_array_row": 8,
    "pressure_array_col": 33,
    "remark": "更新后的备注"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| accessory_name | string | - | 配件名称 |
| accessory_type | string | - | 配件类型：`camera`/`gripper` |
| res_horizontal | int | - | 水平分辨率（相机专用） |
| res_vertical | int | - | 垂直分辨率（相机专用） |
| frame_rate | int | - | 帧率（相机专用） |
| fov_d | float | - | 对角视场角（相机专用） |
| fov_v | float | - | 垂直视场角（相机专用） |
| fov_h | float | - | 水平视场角（相机专用） |
| gripper_type | string | - | 夹爪类型（夹爪专用） |
| gripper_length | float | - | 夹爪长度（夹爪专用） |
| open_min | float | - | 最小开合度（夹爪专用） |
| open_max | float | - | 最大开合度（夹爪专用） |
| visual_sample_freq | int | - | 视觉采样频率（夹爪专用） |
| visual_resolution | int | - | 视觉分辨率（夹爪专用） |
| visual_precision | float | - | 视觉精度（夹爪专用） |
| pressure_sample_freq | int | - | 压力采样频率（夹爪专用） |
| pressure_array_row | int | - | 压力阵列行数（夹爪专用） |
| pressure_array_col | int | - | 压力阵列列数（夹爪专用） |
| remark | string | - | 备注 |

#### 出参

同创建配件出参结构。

---

### 1.4 删除配件

| 属性 | 值 |
|------|-----|
| **方法** | DELETE |
| **路径** | `/api/v1/accessory/{id}` |
| **权限** | `accessory:delete` |

#### 入参（路径参数）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 配件ID |

#### 出参

**成功删除：**
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "success": true,
        "detail": "删除成功"
    }
}
```

**被引用无法删除：**
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "success": false,
        "detail": "该配件已被 2 个设备型号引用，无法删除",
        "related_count": 2,
        "related_type_names": ["Pro 全功能版", "Pro 便携版"]
    }
}
```

---

## 2. 设备型号管理 (DeviceModel)

### 2.1 创建设备型号

| 属性 | 值 |
|------|-----|
| **方法** | POST |
| **路径** | `/api/v1/device-model/` |
| **权限** | `device_model:add` |

#### 入参

```json
{
    "model_name": "Pro-F-2024A",
    "type_name": "Pro 全功能版",
    "accessory_ids": ["6501a7b8c9d0e1f2a3b4c5d6", "6501a7b8c9d0e1f2a3b4c5d7"],
    "urdf": {
        "gripper1": {
            "ac-one": {"x": 33.0, "y": null, "z": null},
            "realman": {"x": 16.0, "y": null, "z": null},
            "franka": {"x": null, "y": null, "z": -10.0},
            "galaxea": {"x": -20.0, "y": null, "z": null}
        }
    },
    "ram_spec": "16GB DDR4 3200MHz",
    "cpu_spec": "Intel Core i7-12700H",
    "disk_spec": "512GB NVMe SSD",
    "mainboard_info": "ASUS ProArt B660",
    "remark": "Pro系列标准型号"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| model_name | string | ✅ | 型号名称（全局唯一，创建后不可修改） |
| type_name | string | ✅ | 设备类型 |
| accessory_ids | array | - | 配件ID列表（数量不限） |
| urdf | object | - | URDF配置：`{gripper1: {robot_type: {x,y,z}}}`，Touch 设备为 `null` |
| ram_spec | string | - | 内存规格 |
| cpu_spec | string | - | CPU规格 |
| disk_spec | string | - | 存储规格 |
| mainboard_info | string | - | 主板信息 |
| remark | string | - | 备注 |

#### 出参

```json
{
    "code": 200,
    "message": "success",
    "data": {
        "id": "6501a7b8c9d0e1f2a3b4c5d8",
        "model_name": "Pro-F-2024A",
        "type_name": "Pro 全功能版",
        "accessory_ids": ["6501a7b8c9d0e1f2a3b4c5d6", "6501a7b8c9d0e1f2a3b4c5d7"],
        "ram_spec": "16GB DDR4 3200MHz",
        "cpu_spec": "Intel Core i7-12700H",
        "disk_spec": "512GB NVMe SSD",
        "mainboard_info": "ASUS ProArt B660",
        "remark": "Pro系列标准型号",
        "create_time": "2024-01-01T12:00:00Z",
        "update_time": "2024-01-01T12:00:00Z",
        "accessories": [
            {
                "accessory_name": "GRP-NP-160",
                "accessory_type": "gripper",
                "gripper_type": "非平动",
                "gripper_length": 280
            },
            {
                "accessory_name": "CAM-4K-60",
                "accessory_type": "camera",
                "res_horizontal": 3840,
                "res_vertical": 2160,
                "frame_rate": 60
            }
        ],
        "urdf": {
            "gripper1": {
                "ac-one": {"x": 33.0, "y": null, "z": null},
                "realman": {"x": 16.0, "y": null, "z": null},
                "franka": {"x": null, "y": null, "z": -10.0},
                "galaxea": {"x": -20.0, "y": null, "z": null}
            }
        },
        "device_count": 12,
        "device_top3": [
            {"sn": "SN0001", "device_name": "设备-001", "status": "使用中", "pc_software_version": "v2.3.1"},
            {"sn": "SN0002", "device_name": "设备-002", "status": "使用中", "pc_software_version": "v2.3.1"},
            {"sn": "SN0003", "device_name": "设备-003", "status": "报废", "pc_software_version": "v2.2.0"}
        ]
    }
}
```

---

### 2.2 查询设备型号列表

| 属性 | 值 |
|------|-----|
| **方法** | GET |
| **路径** | `/api/v1/device-model/` |
| **权限** | `device_model:list` |

#### 入参（查询参数）

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| current | int | - | 页码，默认 1 |
| size | int | - | 每页数量，默认 20 |
| kw | string | - | 搜索关键字，模糊匹配型号名称（不区分大小写） |
| type_name | string | - | 设备类型名称筛选（精确匹配） |

#### 出参

同创建设备型号出参结构（分页格式）。

---

### 2.3 更新设备型号

| 属性 | 值 |
|------|-----|
| **方法** | PUT |
| **路径** | `/api/v1/device-model/{id}` |
| **权限** | `device_model:update` |

#### 入参（路径参数）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 设备型号ID |

#### 入参（请求体）

```json
{
    "type_name": "FastUMI Pro 全功能版",
    "ram_spec": "32GB DDR4 3200MHz",
    "urdf": {
        "gripper1": {
            "ac-one": {"x": 0.6, "y": 0.4, "z": null}
        }
    }
}
```

> **注意**：`model_name` 创建后不可修改，更新接口不接收此字段。

#### 出参

同创建设备型号出参结构。

---

### 2.4 删除设备型号

| 属性 | 值 |
|------|-----|
| **方法** | DELETE |
| **路径** | `/api/v1/device-model/{id}` |
| **权限** | `device_model:delete` |

#### 入参（路径参数）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 设备型号ID |

#### 出参

**成功删除：**
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "success": true,
        "detail": "删除成功"
    }
}
```

**被引用无法删除：**
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "success": false,
        "detail": "该设备型号已被 12 台设备引用，无法删除",
        "related_count": 12
    }
}
```

---

## 3. 设备管理 (Device)

### 3.1 创建设备

| 属性 | 值 |
|------|-----|
| **方法** | POST |
| **路径** | `/api/v1/device/` |
| **权限** | `device:add` |

#### 入参

```json
{
    "tenant_id": "tenant001",
    "sn": "SN20240001",
    "device_name": "生产线-001",
    "model_name": "Pro-F-2024A",
    "camera_sdk_version": "v2.3.1",
    "pc_software_version": "v3.0.0",
    "status": "使用中",
    "remark": "生产线主设备"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| tenant_id | string | - | 租户ID（不传则使用当前用户绑定的租户） |
| sn | string | ✅ | 设备序列号（全局唯一，创建后不可修改） |
| device_name | string | - | 设备名称 |
| model_name | string | ✅ | 关联的设备型号名称 |
| camera_sdk_version | string | - | 相机SDK版本 |
| pc_software_version | string | - | PC软件版本 |
| status | string | - | 设备状态，默认"使用中" |
| scrap_reason | string | - | 报废原因 |
| remark | string | - | 备注 |

#### 出参

```json
{
    "code": 200,
    "message": "success",
    "data": {
        "id": "6501a7b8c9d0e1f2a3b4c5d9",
        "tenant_id": "tenant001",
        "sn": "SN20240001",
        "device_name": "生产线-001",
        "model_name": "Pro-F-2024A",
        "type_name": "Pro 全功能版",
        "camera_sdk_version": "v2.3.1",
        "pc_software_version": "v3.0.0",
        "status": "使用中",
        "remark": "生产线主设备",
        "create_time": "2024-01-01T12:00:00Z",
        "update_time": "2024-01-01T12:00:00Z"
    }
}
```

---

### 3.2 查询设备列表

| 属性 | 值 |
|------|-----|
| **方法** | GET |
| **路径** | `/api/v1/device/` |
| **权限** | `device:list` |

#### 入参（查询参数）

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| current | int | - | 页码，默认 1 |
| size | int | - | 每页数量，默认 20 |
| tenant_id | string | - | 租户ID筛选（精确匹配） |
| kw | string | - | 搜索关键字，模糊匹配设备序列号和设备名称（不区分大小写） |
| model_name | string | - | 设备型号名称筛选（精确匹配） |
| status | string | - | 设备状态筛选（精确匹配），如：使用中、报废 |

#### 出参

同创建设备出参结构（分页格式）。

---

### 3.3 更新设备

| 属性 | 值 |
|------|-----|
| **方法** | PUT |
| **路径** | `/api/v1/device/{id}` |
| **权限** | `device:update` |

#### 入参（路径参数）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 设备ID |

#### 入参（请求体）

```json
{
    "device_name": "生产线-001-更新",
    "model_name": "Pro-F-2024A",
    "camera_sdk_version": "v2.4.0",
    "status": "使用中"
}
```

> **注意**：`sn`（设备序列号）创建后不可修改，更新接口不接收此字段。

#### 出参

同创建设备出参结构。

---

### 3.4 删除设备

| 属性 | 值 |
|------|-----|
| **方法** | DELETE |
| **路径** | `/api/v1/device/{id}` |
| **权限** | `device:delete` |

#### 入参（路径参数）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 设备ID |

#### 出参

```json
{
    "code": 200,
    "message": "success",
    "data": "删除成功"
}
```

---

### 3.5 获取设备统计

| 属性 | 值 |
|------|-----|
| **方法** | GET |
| **路径** | `/api/v1/device/stats` |
| **权限** | `device:stats` |

#### 入参（查询参数）

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| tenant_id | string | - | 租户ID筛选 |

#### 出参

```json
{
    "code": 200,
    "message": "success",
    "data": {
        "total_count": 42,
        "in_use_count": 38,
        "scrapped_count": 4,
        "model_stats": [
            {
                "model_name": "Pro-F-2024A",
                "type_name": "Pro 全功能版",
                "total": 12,
                "in_use": 11,
                "scrapped": 1
            },
            {
                "model_name": "Pro-P-2024B",
                "type_name": "Pro 便携版",
                "total": 8,
                "in_use": 7,
                "scrapped": 1
            },
            {
                "model_name": "Go-2024",
                "type_name": "FastUMI Go",
                "total": 6,
                "in_use": 6,
                "scrapped": 0
            }
        ]
    }
}
```

---

## 错误响应格式

```json
{
    "code": 400,
    "message": "error",
    "detail": "型号名称 'Pro-F-2024A' 已存在"
}
```

---

## 启动方式

```bash
# 开发环境
docker compose -f compose.dev.yaml up -d

# API 文档地址
http://localhost:8001/docs
```
