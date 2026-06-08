# 数据库表结构文档

本文档列出了设备管理系统中的所有数据库表及其字段信息。

---

## camera_accessory

**表说明：** 相机配件表，存储相机配件的基本信息和规格参数


| 字段名称       | 数据类型 | 是否非空 | 默认值            | 主键 | 字段说明   |
| -------------- | -------- | -------- | ----------------- | ---- | ---------- |
| id             | INTEGER  | 否       |                   | 是   | 主键ID     |
| accessory_name | TEXT     | 是       |                   | 否   | 配件名称   |
| res_horizontal | INTEGER  | 是       |                   | 否   | 水平分辨率 |
| res_vertical   | INTEGER  | 是       |                   | 否   | 垂直分辨率 |
| frame_rate     | INTEGER  | 是       |                   | 否   | 帧率       |
| fov_d          | REAL     | 是       |                   | 否   | 对角视场角 |
| fov_v          | REAL     | 是       |                   | 否   | 垂直视场角 |
| fov_h          | REAL     | 是       |                   | 否   | 水平视场角 |
| remark         | TEXT     | 否       |                   | 否   | 备注       |
| create_time    | DATETIME | 否       | CURRENT_TIMESTAMP | 否   | 创建时间   |

## device

**表说明：** 设备表，存储设备的基本信息、状态和关联的设备型号


| 字段名称            | 数据类型 | 是否非空 | 默认值            | 主键 | 字段说明                         |
| ------------------- | -------- | -------- | ----------------- | ---- | -------------------------------- |
| id                  | INTEGER  | 否       |                   | 是   | 主键ID                           |
| model_id            | INTEGER  | 是       |                   | 否   | 设备型号ID（关联device_model表） |
| sn                  | TEXT     | 是       |                   | 否   | 设备序列号                       |
| device_name         | TEXT     | 否       |                   | 否   | 设备名称                         |
| camera_sdk_version  | TEXT     | 否       |                   | 否   | 相机SDK版本                      |
| pc_software_version | TEXT     | 否       |                   | 否   | PC软件版本                       |
| status              | TEXT     | 否       | '使用中'          | 否   | 设备状态（使用中/已报废/维修中） |
| scrap_reason_id     | TEXT     | 否       |                   | 否   | 报废原因id                       |
| remark              | TEXT     | 否       |                   | 否   | 备注                             |
| create_time         | DATETIME | 否       | CURRENT_TIMESTAMP | 否   | 创建时间                         |
| update_time         | DATETIME | 否       | CURRENT_TIMESTAMP | 否   | 更新时间                         |

## device_model

**表说明：** 设备型号表，存储设备型号的详细配置信息


| 字段名称       | 数据类型 | 是否非空 | 默认值 | 主键 | 字段说明                              |
| -------------- | -------- | -------- | ------ | ---- | ------------------------------------- |
| id             |          | 否       |        | 否   | 主键ID                                |
| model_name     |          | 否       |        | 否   | 型号名称                              |
| type_name      |          | 否       |        | 否   | 设备类型ID（关联device_model_type表） |
| gripper_id     |          | 否       |        | 否   | 夹爪配件ID（关联gripper_accessory表） |
| camera_id      |          | 否       |        | 否   | 相机配件ID（关联camera_accessory表）  |
| ram_spec       |          | 否       |        | 否   | 内存规格                              |
| cpu_spec       |          | 否       |        | 否   | CPU规格                               |
| disk_spec      |          | 否       |        | 否   | 存储规格                              |
| mainboard_info |          | 否       |        | 否   | 主板信息                              |
| remark         |          | 否       |        | 否   | 备注                                  |
| create_time    |          | 否       |        | 否   | 创建时间                              |
| update_time    |          | 否       |        | 否   | 更新时间                              |

## device_model_type

**表说明：** 设备型号类型表，定义设备型号的分类类型


| 字段名称  | 数据类型 | 是否非空 | 默认值 | 主键 | 字段说明 |
| --------- | -------- | -------- | ------ | ---- | -------- |
| id        | INTEGER  | 否       |        | 是   | 主键ID   |
| type_name | TEXT     | 是       |        | 否   | 类型名称 |

## gripper_accessory

**表说明：** 夹爪配件表，存储夹爪配件的基本信息和规格参数


| 字段名称             | 数据类型 | 是否非空 | 默认值            | 主键 | 字段说明                         |
| -------------------- | -------- | -------- | ----------------- | ---- | -------------------------------- |
| id                   | INTEGER  | 否       |                   | 是   | 主键ID                           |
| accessory_name       | TEXT     | 是       |                   | 否   | 配件名称                         |
| gripper_type         | INTEGER  | 是       |                   | 否   | 夹爪类型ID（关联gripper_type表） |
| gripper_length       | REAL     | 是       |                   | 否   | 夹爪长度                         |
| open_min             | REAL     | 是       |                   | 否   | 最小开合度                       |
| open_max             | REAL     | 是       |                   | 否   | 最大开合度                       |
| visual_sample_freq   | INTEGER  | 否       |                   | 否   | 视觉采样频率                     |
| visual_resolution    | INTEGER  | 否       |                   | 否   | 视觉分辨率                       |
| visual_precision     | REAL     | 否       |                   | 否   | 视觉精度                         |
| pressure_sample_freq | INTEGER  | 否       |                   | 否   | 压力采样频率                     |
| pressure_array_row   | INTEGER  | 否       |                   | 否   | 压力阵列行数                     |
| pressure_array_col   | INTEGER  | 否       |                   | 否   | 压力阵列列数                     |
| remark               | TEXT     | 否       |                   | 否   | 备注                             |
| create_time          | DATETIME | 否       | CURRENT_TIMESTAMP | 否   | 创建时间                         |

## gripper_type

**表说明：** 夹爪类型表，定义夹爪的分类类型


| 字段名称  | 数据类型 | 是否非空 | 默认值 | 主键 | 字段说明 |
| --------- | -------- | -------- | ------ | ---- | -------- |
| id        | INTEGER  | 否       |        | 是   | 主键ID   |
| type_name | TEXT     | 是       |        | 否   | 类型名称 |

## scrap_reason_dict

**表说明：** 报废原因字典表，存储设备报废的原因


| 字段名称    | 数据类型 | 是否非空 | 默认值 | 主键 | 字段说明     |
| ----------- | -------- | -------- | ------ | ---- | ------------ |
| id          | INTEGER  | 否       |        | 是   | 主键ID       |
| reason_name | TEXT     | 是       |        | 否   | 报废原因名称 |

## urdf_offset_config

**表说明：** URDF偏移配置表，存储机器人URDF文件的偏移量配置


| 字段名称     | 数据类型      | 是否非空 | 默认值 | 主键 | 字段说明                         |
| ------------ | ------------- | -------- | ------ | ---- | -------------------------------- |
| model_id     | INTEGER       | 是       |        | 否   | 设备型号ID（关联device_model表） |
| robot_type   | VARCHAR(50)   | 是       |        | 否   | 机器人类型                       |
| axis         | CHAR(1)       | 是       |        | 否   | 坐标轴                           |
| offset_value | DECIMAL(10,2) | 是       |        | 否   | 偏移值                           |
