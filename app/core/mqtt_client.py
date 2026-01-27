import asyncio
import random
from gmqtt import Client as MQTTClient
from app.core.config import settings
from app.core.logging_config import logger
from app.services.device_service import DeviceService
from app.services.metrics_service import MetricsService
import json


class MQTTManager:
    def __init__(self):
        self.client = MQTTClient(client_id=None)
        self._shutdown = asyncio.Event()

    async def connect(self):
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.on_disconnect = self.on_disconnect
        self.client.set_auth_credentials(settings.mqtt_username, settings.mqtt_password)
        logger.info(
            f"MQTT start connect {settings.mqtt_broker_url} {settings.mqtt_broker_port}"
        )
        await self.client.connect(
            settings.mqtt_broker_url, settings.mqtt_broker_port, keepalive=60
        )

    async def start(self) -> None:
        backoff = 1
        while not self._shutdown.is_set():
            try:
                await self.connect()
                logger.info("MQTT connected & ready")
                return
            except Exception as e:
                logger.error(f"MQTT connection failed: {e}")

            delay = min(backoff + random.uniform(0, 1), 30)
            logger.info(f"Retry in {delay:.1f}s")
            try:
                await asyncio.wait_for(self._shutdown.wait(), timeout=delay)
                break
            except asyncio.TimeoutError:
                pass
            backoff = min(backoff * 2, 30)
        logger.info("MQTT task cancelled.")

    async def stop(self) -> None:
        """供 lifespan 或信号处理器调用"""
        self._shutdown.set()

    async def disconnect(self):
        await self.client.disconnect()

    def on_connect(self, client, flags, rc, properties):
        logger.info(f"MQTT Connected: rc={rc}")
        self.client.subscribe("devices/+/+/heartbeat", qos=0)
        self.client.subscribe("devices/+/+/versions", qos=1)
        self.client.subscribe("devices/+/+/poweron", qos=2)
        self.client.subscribe("devices/+/+/poweroff", qos=2)
        self.client.subscribe("devices/+/+/status", qos=1)
        self.client.subscribe("devices/+/+/robot_info", qos=0)
        self.client.subscribe("devices/+/+/diagnosis", qos=1)

    def on_message(self, client, topic, payload, qos, properties):
        try:
            parts = topic.split("/")  # ["devices", "<product>", "<sn>", "topic"]
            # product = parts[1]
            sn = parts[2]
            topic = parts[3]
            data = payload.decode()
            # logger.info(f"MQTT Message received from {product} {sn} {topic}: {data}")
            if topic == "heartbeat":
                asyncio.create_task(DeviceService.update_device_heartbeat(sn))
            elif topic == "versions":
                asyncio.create_task(DeviceService.update_device_versions(sn, data))
            elif topic == "status":
                asyncio.create_task(DeviceService.update_device_status(sn, data))
            elif topic == "robot_info":
                try:
                    raw = json.loads(data)
                except ValueError:
                    logger.warning("Received invalid JSON")
                    return
                asyncio.create_task(
                    DeviceService.update_device_sys_info(sn, raw["sys_info"])
                )
                asyncio.create_task(
                    DeviceService.update_device_motor_info(sn, raw["motor_info"])
                )
                asyncio.create_task(MetricsService.insert_metrics(sn, raw))
            elif topic == "diagnosis":
                asyncio.create_task(DeviceService.update_device_diagnosis(sn, data))
            elif topic == "poweron":
                pass
            elif topic == "poweroff":
                pass

        except Exception as e:
            logger.error(f"Failed to process heartbeat: {e}")

    def on_disconnect(self, client, packet, exc=None):
        logger.info("MQTT Disconnected")

    async def publish(self, topic: str, payload: str, qos=1, retain=False):
        logger.info(f"mqtt publish {topic} {payload} {qos} {retain}")
        self.client.publish(topic, payload, qos=qos, retain=retain)


mqtt_manager = MQTTManager()
