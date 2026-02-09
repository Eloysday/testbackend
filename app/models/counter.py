from beanie import Document
from pydantic import BaseModel


class TaskCounterId(BaseModel):
    """复合主键，用于标识计数器"""

    date_str: str  # YYYYMMDD 格式的日期字符串
    scene_type: str  # SceneType 的 value，例如 'W', 'B', 'C', 'D'


class TaskCounter(Document):
    """任务外部ID计数器模型"""

    id: TaskCounterId  # 使用复合主键
    sequence_number: int = 0  # 当前序列号

    class Settings:
        name = "task_counters"
        use_state_management = True
