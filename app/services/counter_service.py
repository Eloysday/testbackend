from datetime import datetime
from app.models.counter import TaskCounter, TaskCounterId
from app.models.task import SceneType


class CounterService:
    @staticmethod
    async def get_next_out_task_id(scene_type: SceneType) -> str:
        """
        获取下一个 out_task_id。
        规则: YYYYMMDD + scene_type.value + 三位数字序列 (例如: 20260101W001)
        """
        today_str = datetime.now().strftime("%Y%m%d")
        counter_id = TaskCounterId(date_str=today_str, scene_type=scene_type.value)

        # 获取底层的 Motor 集合
        collection = TaskCounter.get_motor_collection()

        # 构建查询和更新操作
        # 注意：MongoDB 中的 _id 对应我们的 Pydantic 模型的 id 字段
        query_filter = {
            "_id": counter_id.dict()
        }  # 使用 counter_id.dict() 作为 _id 的值
        update_operation = {"$inc": {"sequence_number": 1}}
        options = {
            "upsert": True,
            "return_document": True,
        }  # return_document=True 对应 ReturnDocument.AFTER

        # 执行 find_one_and_update
        raw_result = await collection.find_one_and_update(
            query_filter, update_operation, **options
        )

        if raw_result is None:
            # 理论上 upsert=True 会确保返回一个文档
            raise RuntimeError(
                f"Failed to find or create counter for {today_str}-{scene_type.value}"
            )

        # 将原始结果转换回 Pydantic 模型实例
        # 使用 model_validate 而不是 model_construct 可以进行验证
        counter_doc = TaskCounter.model_validate(raw_result)

        # 格式化序号为三位数
        formatted_sequence = f"{counter_doc.sequence_number:03d}"

        # 组合生成 out_task_id
        out_task_id = f"{today_str}{scene_type.value}{formatted_sequence}"

        return out_task_id
