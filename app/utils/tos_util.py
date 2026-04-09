import os
import time
from typing import List, Optional, Dict
import tos
from pathlib import Path
from tos.exceptions import TosClientError
from concurrent.futures import ThreadPoolExecutor, as_completed
from app.core.logging_config import logger
from app.schemas.tos_config_schema import TOSConfigSecretResolved

DELIVERY_DOWNLOAD_DIR = Path("/code/delivery_downloads")
DELIVERY_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

DELIVERY_ALLOWED_FILENAMES = {
    "clamp_data_tum.txt",
    "merged_trajectory.txt",
    "timestamps.csv",
    "video.mp4",
}


class TOSDeliveryUtil:
    """
    火山TOS交付工具（TB级数据适配 | 纯内网复制 | 目录CDN | 附下载工具指引）
    适配：TOS SDK 2.9.0 | 零本地磁盘占用 | 零公网流量费
    """

    def __init__(
        self,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        endpoint: str = "",
        region: str = "",
        distribute_bucket: str = "",
        cdn_domain: str = "",
        distribute_prefix: str = "delivery",
        copy_workers: int = 20,  # 高并发适配海量数据
    ):
        self.ak = access_key or os.getenv("TOS_AK")
        self.sk = secret_key or os.getenv("TOS_SK")
        self.region = region
        self.endpoint = endpoint
        self.distribute_bucket = distribute_bucket
        self.cdn_domain = cdn_domain
        self.distribute_prefix = distribute_prefix.strip().strip("/")
        self.copy_workers = copy_workers

        self._validate_config()
        self.client = self._init_tos_client()

    def _validate_config(self) -> None:
        if not all([self.ak, self.sk, self.distribute_bucket, self.cdn_domain]):
            raise ValueError("配置不完整！请确保AK/SK、分发桶、CDN域名已配置")

    def _init_tos_client(self) -> tos.TosClientV2:
        try:
            client = tos.TosClientV2(
                ak=self.ak,
                sk=self.sk,
                region=self.region,
                endpoint=self.endpoint,
            )
            return client
        except TosClientError as e:
            raise RuntimeError(f"TOS客户端初始化失败：{str(e)}")

    def _list_all_objects(self, bucket: str, prefix: str) -> List[dict]:
        """递归列出所有文件（适配海量数据分页）"""
        all_objects = []
        marker = ""
        prefix = prefix.rstrip("/") + "/"
        while True:
            resp = self.client.list_objects(
                bucket=bucket, prefix=prefix, marker=marker, max_keys=1000, delimiter=""
            )
            if resp.contents:
                all_objects.extend([obj for obj in resp.contents if obj.key != prefix])
            if not resp.is_truncated:
                break
            marker = resp.next_marker
        return all_objects

    def _copy_single_object(self, src_bucket: str, src_key: str, dst_key: str) -> None:
        """2.9.0纯内网复制（无本地落地）"""
        try:
            self.client.copy_object(
                self.distribute_bucket, dst_key, src_bucket=src_bucket, src_key=src_key
            )
        except TosClientError as e:
            raise RuntimeError(f"复制失败 {src_key} → {dst_key}：{str(e)}")

    def batch_copy_folders(
        self, src_bucket: str, folder_paths: List[str], delivery_id: str
    ) -> str:
        """海量数据内网批量复制"""
        if not folder_paths:
            raise ValueError("文件夹路径列表不能为空")

        target_prefix = f"{self.distribute_prefix}/{delivery_id}/"
        copy_tasks = []
        unexist_data = []
        # logger.info(f"folder_paths {folder_paths}")
        for folder in folder_paths:
            folder = folder.rstrip("/") + "/"
            dst_folder = Path(*Path(folder).parts[2:]).as_posix() + "/"
            objects = [
                obj
                for obj in self._list_all_objects(src_bucket, folder)
                if Path(obj.key).name in DELIVERY_ALLOWED_FILENAMES
            ]
            if len(objects) == 0:
                unexist_data.append(folder)
                logger.error(f"{folder} 白名单文件数据找不到")
            else:
                for obj in objects:
                    relative_path = obj.key.replace(folder, "", 1)
                    dst_key = f"{target_prefix}{dst_folder}{relative_path}"
                    copy_tasks.append((src_bucket, obj.key, dst_key))

        if not copy_tasks:
            raise RuntimeError("无可用文件进行复制")

        # 高并发复制
        logger.info(
            f"🚀 开始内网复制：共 {len(copy_tasks)} 个文件 | 并发数 {self.copy_workers} | 其中 {len(unexist_data)} 条数据找不到"
        )
        start_time = time.time()
        with ThreadPoolExecutor(max_workers=self.copy_workers) as executor:
            futures = [
                executor.submit(self._copy_single_object, *task) for task in copy_tasks
            ]
            completed = 0
            for future in as_completed(futures):
                if exc := future.exception():
                    raise RuntimeError(f"批量复制失败：{str(exc)}")
                completed += 1
                if completed % 200 == 0:
                    progress = (completed / len(copy_tasks)) * 100
                    print(f"📊 进度：{completed}/{len(copy_tasks)} ({progress:.1f}%)")

        cost_time = time.time() - start_time
        logger.info(f"✅ 复制完成！耗时 {cost_time:.2f} 秒 | 目标目录：{target_prefix}")
        return target_prefix, cost_time, len(copy_tasks), len(unexist_data)

    def generate_delivery_info(
        self,
        target_prefix: str,
        delivery_id: str,
        cost_time: float,
        total_count: int,
        unexist_data_count: int,
    ) -> Dict[str, str]:
        """生成交付信息（含CDN地址+下载指引）"""
        # 核心目录CDN地址
        root_cdn_url = f"{self.cdn_domain}/{target_prefix.lstrip('/')}"

        # 生成文件列表（供客户核对）
        file_list = []
        objects = self._list_all_objects(self.distribute_bucket, target_prefix)
        for obj in objects:
            file_cdn_url = f"{self.cdn_domain}/{obj.key.lstrip('/')}"
            file_list.append(f"{file_cdn_url}")

        self._save_file_list(delivery_id, file_list)
        return {
            "success": True,
            "cost_time": cost_time,
            "delivery_id": delivery_id,
            "cdn_url": root_cdn_url,
            "total_count": total_count,
            "complete_count": str(len(objects)),
            "file_list": file_list,
            "unexist_data_count": unexist_data_count,
        }

    def _save_file_list(self, delivery_id: str, file_list: list[str]):
        if not file_list:
            return None

        try:
            txt_file = DELIVERY_DOWNLOAD_DIR / f"{str(delivery_id)}.txt"
            open(txt_file, "w", encoding="utf-8").write("\n".join(file_list))
            logger.info(f"文件列表已保存: TXT={txt_file}")
        except Exception as e:
            logger.error(f"保存文件列表失败: {e}")
            return None

    def process_delivery(
        self, src_bucket: str, folder_paths: List[str], delivery_id: str
    ) -> Dict[str, str]:
        """完整交付流程"""
        logger.info(f"\n========== 开始处理交付单：{delivery_id} ==========")
        # 1. 内网复制
        target_prefix, cost_time, total_count, unexist_data_count = (
            self.batch_copy_folders(src_bucket, folder_paths, delivery_id)
        )
        # 2. 生成交付信息
        delivery_info = self.generate_delivery_info(
            target_prefix, delivery_id, cost_time, total_count, unexist_data_count
        )
        # 3. 输出结果
        logger.info("\n🎉 交付完成！核心信息：")
        for k, v in delivery_info.items():
            if k != "file_list":
                logger.info(f"   {k}：{v}")
        return delivery_info


def tos_delivery(
    delivery_id: str,
    session_path_list: List[str],
    tos_config: TOSConfigSecretResolved,
):
    try:
        util = TOSDeliveryUtil(
            access_key=tos_config.tos_ak,
            secret_key=tos_config.tos_sk,
            distribute_bucket=tos_config.tos_dis_bucket,
            cdn_domain=tos_config.tos_cdn,
            region=tos_config.tos_region,
            endpoint=tos_config.tos_endpoint,
            distribute_prefix=tos_config.tos_dis_bucket_prefix,
            copy_workers=100,
        )
        return util.process_delivery(
            tos_config.tos_src_bucket, session_path_list, delivery_id
        )
    except Exception as e:
        return {"success": False, "msg": str(e)}


# ==================== 运行示例 ====================
# if __name__ == "__main__":
#     # 执行交付
#     DELIVERY_ID = "DEL20260305005"
#     FOLDER_PATHS = [
#         "all_raw_data/20260210/task_20260209K039_Add_water_to_the_small_bowl_2/background_01/multi_sessions_20260210_091401/session_010",
#         "all_raw_data/20260129/task_20250128O023_Transfer_and_align_the_water_cup/background_01/multi_sessions_20260129_090045/session_002",
#         "all_raw_data/20260203/task_20260108L004_Weigh_the_liquid_place_a_funnel_on_the_flask_and_transfer_the_liquid_from_the_graduated_cylinder_to_the_flask_20260203_1/background_01/multi_sessions_20260203_092254/session_001",
#     ]
#     tos_delivery(DELIVERY_ID, FOLDER_PATHS)
