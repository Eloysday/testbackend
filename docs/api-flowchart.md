# API业务流程图

```mermaid
flowchart TD
    A["登录 /auth/login"] --> B["获取用户资料 /user/profile"]
    B --> C["权限校验 (require_permissions)"]

    C --> D["任务管理 /task"]
    D --> D1["创建任务 /task (POST)"]
    D --> D2["任务列表 /task (GET)"]
    D --> D3["导入任务 /task/import_tasks"]
    D --> D4["上传任务视频 /task/{id}/upload_video"]

    C --> E["排期管理 /subtask"]
    E --> E1["创建排期 /subtask (POST)"]
    E --> E2["排期列表 /subtask (GET)"]
    E --> E3["批量复制 /subtask/batch_copy"]
    E --> E4["导出排期 /subtask/export"]
    E --> E5["今日任务 /subtask/today_tasks"]
    E --> E6["上传排期图像 /subtask/{id}/upload_image"]

    C --> F["数据采集 /data"]
    F --> F1["上传数据 /data (POST)"]
    F --> F2["导入数据 /data/insert"]
    F --> F3["数据列表 /data (GET)"]
    F --> F4["数据导出 /data/export"]
    F --> F5["数据预览 /data/{id}/preview (触发转码)"]

    C --> G["交付管理 /delivery"]
    G --> G1["创建交付 /delivery (POST)"]
    G1 --> G2["交付预览 /delivery/preview"]
    G2 --> G3["执行交付 /delivery/{id}/execute (后台任务)"]
    G3 --> G4["TOS 上传/发布"]
    G4 --> G5{"成功?"}
    G5 -->|是| G6["状态更新 published"]
    G5 -->|否| G7["状态更新 tos_failed"]
    G7 --> G8["重试 /delivery/{id}/retry-tos"]

    C --> H["统计 /statistics"]
    H --> H1["总量统计 /statistics/total"]
    H --> H2["日统计 /statistics/daily_total"]
    H --> H3["任务进度 /statistics/task_progress"]

    C --> I["基础数据"]
    I --> I1["组织 /tenant"]
    I --> I2["外包公司 /company"]
    I --> I3["项目 /project"]
    I --> I4["场景 /scene"]
    I --> I5["工位 /workstation"]
```
