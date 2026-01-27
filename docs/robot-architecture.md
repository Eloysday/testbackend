# 系统架构文档

## 架构图
```mermaid
graph TB
    subgraph 项目端层
        WebUI[Web管理后台<br/>Vue]
        MobileApp[移动端APP<br/>React Native/Flutter]
        RobotWorkstation[机器人工位<br/>MQTT Client]
        ThirdParty[第三方系统<br/>REST API]
    end

    subgraph 接入层
        APIGateway[API网关<br/>Nginx]
        MQTTBroker[MQTT Broker<br/>EMQX]
    end

    subgraph 应用服务层
        FastAPI[FastAPI主服务<br/>Uvicorn]
        AuthService[认证服务<br/>JWT]
        WorkstationService[工位管理服务]
        CustomerService[项目管理服务]
        PermissionService[权限服务]
        MQTTService[MQTT消息服务]
        TaskQueue[异步任务队列<br/>Celery+Redis]
    end

    subgraph 数据存储层
        MongoDB[(MongoDB<br/>业务数据库)]
        Redis[(Redis<br/>缓存/会话)]
        SSO[SSO<br/>文件存储]
    end

    subgraph 监控运维
        Prometheus[监控<br/>Prometheus]
        Grafana[可视化<br/>Grafana]
        ELK[日志系统<br/>EFK]
    end

    WebUI --> APIGateway
    MobileApp --> APIGateway
    RobotWorkstation --> MQTTBroker
    ThirdParty --> APIGateway

    APIGateway --> FastAPI
    MQTTBroker --> MQTTService

    FastAPI --> AuthService
    FastAPI --> WorkstationService
    FastAPI --> CustomerService
    FastAPI --> PermissionService

    MQTTService --> WorkstationService

    WorkstationService --> MongoDB
    CustomerService --> MongoDB
    PermissionService --> MongoDB

    FastAPI --> Redis
    FastAPI --> TaskQueue

    TaskQueue --> MongoDB
    TaskQueue --> SSO

    FastAPI --> Prometheus
    MQTTBroker --> Prometheus