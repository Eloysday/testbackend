# 机器人管理平台 MQTT 接口文档（V1.0）

> 协议版本：MQTT 5/3.1.1  
> 字符集：UTF-8  
> 传输层：TCP/TLS（默认 1883/8883）
> qa地址: 192.168.1.106
> 生产地址: mqtt.lumosbot.tech
---

## 1. 功能概述
工位和云的主要交互通道；
- 工位状态上报
- 云下发指令，控制，升级等

---

## 2. 主题规范

| 主题模板 | 方向 | QoS | retain | 频率 | 描述 |
|----------|------|-----|--------|------|------|
| `workstations/{workstation_type}/{workstation_id}/{topic}` | 上行 | 0 | 0 | 1 次/30 s | 工位心跳 |

> 说明  
> 1. `{workstation_type}` 工位型号（LUS, NIX, MOS）
> 2. `{workstation_id}` 工位SN
> 2. `{topic}` 业务主题
> 3. QoS=0: 最多一次；QoS=1: 最少一次; QoS=2: 只有一次
> 4. retain=0: 不缓存消息 retain=1: 缓存最后一条消息

---

## 3. 消息格式

### 3.1 心跳上行
- topic： workstations/{workstation_type}/{workstation_id}/heartbeat
- 方向：上行
- QoS：0
- 频率：1 次/30 s

```json
// 暂空，后期根据需要增加
```

### 3.2.1 上报当前机器人的软件版本
- topic： workstations/{workstation_type}/{workstation_id}/versions
- 方向：上行
- QoS：1
- 频率：启动时（变化时）上报
```json
{
  "motion_control": "0.0.2",    // 运控版本
  "voice": "0.1.2"              // 语音版本
}
```

### 3.2.2 推送机器人的软件版本
- topic： workstations/{workstation_type}/{workstation_id}/pub_versions
- 方向：下行
- QoS：1
- 频率：云端发版时下发一次
```json
{
  "motion_control": "0.0.2",    // 运控版本
  "voice": "0.1.2"              // 语音版本
}
```

### 3.3 机器人上报状态
- topic： workstations/{workstation_type}/{workstation_id}/status
- 方向：上行
- QoS：1
- 频率：变化时上报
```json
{
  "status": "WORKING",    // 状态：IDLE, WORKING, FAULT
  "detail": ""            // 状态详情
}
```
