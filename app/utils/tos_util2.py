import os
import time
import re
import shutil
import zipfile
import uuid
from typing import List, Optional, Dict, Tuple, Set
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import tos
from tos.exceptions import TosClientError

from app.core.config import settings
from app.core.logging_config import logger

LOCAL_WORK_DIR = Path("/data/delivery")
LOCAL_WORK_DIR.mkdir(parents=True, exist_ok=True)


class TOSDeliveryUtil:
    """
    火山TOS交付工具
    目录结构：/data/delivery/<delivery_id>/<taskid>/<random_id>/<session内部原始结构>
    """

    def __init__(
        self,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        endpoint: str = "",
        region: str = "",
        src_bucket: str = "",
        distribute_bucket: str = "",
        cdn_domain: str = "",
        download_workers: int = 50,
        upload_workers: int = 20,
        auto_cleanup: bool = True,
        task_info: Optional[Dict[str, str]] = None,
    ):
        self.ak = access_key or os.getenv("TOS_AK")
        self.sk = secret_key or os.getenv("TOS_SK")
        self.region = region
        self.endpoint = endpoint
        self.src_bucket = src_bucket
        self.distribute_bucket = distribute_bucket
        self.cdn_domain = cdn_domain
        self.download_workers = download_workers
        self.upload_workers = upload_workers
        self.auto_cleanup = auto_cleanup
        self.task_info = task_info or {}

        self._validate_config()
        self.client = self._init_tos_client()

    def _validate_config(self) -> None:
        if not all(
            [self.ak, self.sk, self.src_bucket, self.distribute_bucket, self.cdn_domain]
        ):
            raise ValueError("配置不完整！")

    def _init_tos_client(self) -> tos.TosClientV2:
        try:
            return tos.TosClientV2(
                ak=self.ak,
                sk=self.sk,
                region=self.region,
                endpoint=self.endpoint,
            )
        except TosClientError as e:
            raise RuntimeError(f"TOS客户端初始化失败：{str(e)}")

    def _extract_taskid(self, session_path: str) -> str:
        """从路径中提取taskid"""
        match = re.search(r"task_([A-Za-z0-9]+)_[^/]+", session_path)
        if match:
            return match.group(1)
        match = re.search(r"task_([A-Za-z0-9]+)(?:/|_)", session_path)
        if match:
            return match.group(1)
        raise ValueError(f"无法从路径 {session_path} 中提取taskid")

    def _generate_random_id(self) -> str:
        """生成8位随机字符串"""
        return uuid.uuid4().hex[:8]

    def _get_zip_filename(self, taskid: str, used_names: Set[str]) -> str:
        """生成zip文件名（不含扩展名）"""
        base_name = self.task_info.get(taskid, taskid)

        if base_name not in used_names:
            used_names.add(base_name)
            return base_name

        counter = 1
        while f"{base_name}_{counter}" in used_names:
            counter += 1

        new_name = f"{base_name}_{counter}"
        used_names.add(new_name)
        logger.warning(f"检测到重名 '{base_name}'，已重命名为 '{new_name}'")
        return new_name

    def _list_all_objects(self, bucket: str, prefix: str) -> List[dict]:
        """递归列出所有文件"""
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

    def _download_single_file(
        self,
        taskid: str,
        random_id: str,
        src_key: str,
        session_path: str,  # 原始session路径前缀
        delivery_dir: Path,
    ) -> Tuple[bool, str]:
        """
        下载单个文件，保留session内部目录结构
        例如：
        src_key: all_raw_data/.../session_010/right_hand_xxx/Vive_Poses/file.txt
        session_path: all_raw_data/.../session_010/
        本地保存: delivery_dir/taskid/random_id/right_hand_xxx/Vive_Poses/file.txt
        """
        local_file_path = None
        try:
            # 计算相对路径（去掉session_path前缀）
            if src_key.startswith(session_path):
                relative_path = src_key[len(session_path) :].lstrip("/")
            else:
                # 如果路径不匹配，使用basename作为fallback
                relative_path = os.path.basename(src_key)
                logger.warning(f"路径前缀不匹配，使用文件名: {src_key}")

            # 构建本地路径：delivery_dir / taskid / random_id / relative_path
            local_file_path = delivery_dir / taskid / random_id / relative_path
            local_file_path.parent.mkdir(parents=True, exist_ok=True)

            # 流式下载
            response = self.client.get_object(self.src_bucket, src_key)

            with open(local_file_path, "wb") as f:
                while True:
                    chunk = response.read(8192)
                    if not chunk:
                        break
                    f.write(chunk)

            return True, src_key

        except Exception as e:
            logger.error(f"下载失败 {src_key}: {str(e)}")
            if local_file_path and local_file_path.exists():
                try:
                    local_file_path.unlink()
                except Exception:
                    logger.error("unlink失败")
            return False, str(e)

    def _upload_single_zip(self, zip_path: Path, dst_key: str) -> Tuple[bool, str]:
        """上传单个zip文件"""
        try:
            with open(zip_path, "rb") as f:
                self.client.put_object(self.distribute_bucket, dst_key, content=f)
            return True, dst_key
        except Exception as e:
            logger.error(f"上传失败 {dst_key}: {str(e)}")
            return False, str(e)

    def _create_zip_for_taskid(
        self, delivery_dir: Path, taskid: str, used_names: Set[str]
    ) -> Optional[Tuple[Path, str]]:
        """打包指定taskid"""
        task_dir = delivery_dir / taskid
        if not task_dir.exists():
            logger.warning(f"目录不存在，跳过打包: {task_dir}")
            return None

        zip_name = self._get_zip_filename(taskid, used_names)
        zip_filename = f"{zip_name}.zip"
        zip_path = delivery_dir / zip_filename

        try:
            logger.info(f"📦 开始打包 {taskid} → {zip_filename} ...")

            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                # 遍历taskid下的所有random_id目录
                for random_dir in task_dir.iterdir():
                    if random_dir.is_dir():
                        # 保留random_id内部的完整目录结构
                        for file_path in random_dir.rglob("*"):
                            if file_path.is_file():
                                # 在zip中保持 taskid/random_id/内部结构
                                arcname = f"{taskid}/{random_dir.name}/{file_path.relative_to(random_dir)}"
                                zipf.write(file_path, arcname)

            # 计算压缩率
            original_size = sum(
                f.stat().st_size for f in task_dir.rglob("*") if f.is_file()
            )
            zip_size = zip_path.stat().st_size
            ratio = (1 - zip_size / original_size) * 100 if original_size > 0 else 0

            logger.info(
                f"✅ 打包完成 {zip_filename} | 原大小: {original_size / 1024 / 1024:.1f}MB | 压缩率: {ratio:.1f}%"
            )

            return zip_path, zip_name

        except Exception as e:
            logger.error(f"打包失败 {taskid}: {str(e)}")
            return None

    def _cleanup_local_dir(self, delivery_dir: Path, delivery_id: str) -> bool:
        """清理本地目录"""
        try:
            if not delivery_dir.exists():
                return True

            expected_path = LOCAL_WORK_DIR / delivery_id
            if delivery_dir.resolve() != expected_path.resolve():
                logger.error(f"路径安全检查失败: {delivery_dir}")
                return False

            shutil.rmtree(delivery_dir)
            logger.info(f"🧹 已清理本地目录: {delivery_dir}")
            return True
        except Exception as e:
            logger.error(f"清理失败 {delivery_dir}: {str(e)}")
            return False

    def batch_process_folders(
        self, folder_paths: List[str], delivery_id: str
    ) -> Tuple[Path, Dict, int, int, List[Tuple], float, float]:
        """批量处理流程"""
        if not folder_paths:
            raise ValueError("文件夹路径列表不能为空")

        delivery_dir = LOCAL_WORK_DIR / delivery_id
        if delivery_dir.exists():
            shutil.rmtree(delivery_dir)
        delivery_dir.mkdir(parents=True, exist_ok=True)

        # 1. 收集下载任务
        # download_tasks: [(taskid, random_id, src_key, session_path), ...]
        download_tasks = []
        taskid_map = {}  # {taskid: {random_id: [src_keys]}}
        unexist_data = []

        logger.info(f"🔍 开始扫描 {len(folder_paths)} 个文件夹...")

        for folder in folder_paths:
            folder = folder.rstrip("/") + "/"
            try:
                current_taskid = self._extract_taskid(folder)
            except ValueError:
                logger.error(f"无法解析taskid: {folder}")
                unexist_data.append(folder)
                continue

            objects = self._list_all_objects(self.src_bucket, folder)
            if not objects:
                unexist_data.append(folder)
                logger.error(f"{folder} 数据找不到")
                continue

            random_id = self._generate_random_id()

            if current_taskid not in taskid_map:
                taskid_map[current_taskid] = {}
            taskid_map[current_taskid][random_id] = []

            display_name = self.task_info.get(current_taskid, current_taskid)
            logger.info(
                f"   📁 {current_taskid}({display_name})/{random_id} ← {folder}"
            )

            for obj in objects:
                # 记录原始session_path用于计算相对路径
                download_tasks.append((current_taskid, random_id, obj.key, folder))
                taskid_map[current_taskid][random_id].append(obj.key)

        if not download_tasks:
            raise RuntimeError("无可用文件进行处理")

        total_files = len(download_tasks)
        logger.info(f"📋 扫描完成：{total_files}个文件，{len(taskid_map)}个taskid")

        # 2. 并发下载（保留内部目录结构）
        logger.info(f"⬇️ 开始下载：并发数 {self.download_workers}")
        download_start = time.time()
        success_count = 0
        failed_keys = []

        with ThreadPoolExecutor(max_workers=self.download_workers) as executor:
            future_to_task = {
                executor.submit(
                    self._download_single_file,
                    taskid,
                    random_id,
                    src_key,
                    session_path,  # 传入原始路径
                    delivery_dir,
                ): (taskid, random_id, src_key)
                for taskid, random_id, src_key, session_path in download_tasks
            }

            completed = 0
            for future in as_completed(future_to_task):
                taskid, random_id, src_key = future_to_task[future]
                try:
                    success, msg = future.result()
                    if success:
                        success_count += 1
                    else:
                        failed_keys.append(src_key)
                        logger.error(f"下载失败: {src_key}")
                except Exception as e:
                    failed_keys.append(src_key)
                    logger.error(f"下载异常: {src_key} - {str(e)}")

                completed += 1
                if completed % 100 == 0 or completed == total_files:
                    progress = (completed / total_files) * 100
                    logger.info(
                        f"📥 下载进度：{completed}/{total_files} ({progress:.1f}%)"
                    )

        download_time = time.time() - download_start
        logger.info(
            f"✅ 下载完成：成功 {success_count}/{total_files}，耗时 {download_time:.2f}秒"
        )

        # 3. 打包（使用name命名，处理重名）
        logger.info("📦 开始打包阶段...")
        zip_files = []
        used_names = set()

        for taskid in taskid_map.keys():
            result = self._create_zip_for_taskid(delivery_dir, taskid, used_names)
            if result:
                zip_path, zip_name = result
                zip_files.append((taskid, zip_path, zip_name))

        if not zip_files:
            raise RuntimeError("所有打包任务失败")

        # 4. 上传
        logger.info(f"⬆️ 开始上传：{len(zip_files)}个zip包")
        upload_start = time.time()
        uploaded_zips = []

        with ThreadPoolExecutor(max_workers=self.upload_workers) as executor:
            future_to_zip = {}
            for taskid, zip_path, zip_name in zip_files:
                dst_key = f"delivery/{delivery_id}/{zip_path.name}"
                future = executor.submit(self._upload_single_zip, zip_path, dst_key)
                future_to_zip[future] = (taskid, dst_key, zip_path, zip_name)

            for future in as_completed(future_to_zip):
                taskid, dst_key, zip_path, zip_name = future_to_zip[future]
                try:
                    success, msg = future.result()
                    if success:
                        cdn_url = f"{self.cdn_domain}/{dst_key}"
                        uploaded_zips.append(
                            (
                                taskid,
                                dst_key,
                                cdn_url,
                                zip_path.stat().st_size,
                                zip_name,
                                len(taskid_map[taskid]),
                            )
                        )
                        logger.info(f"✅ 上传成功: {zip_path.name}")
                    else:
                        logger.error(f"❌ 上传失败: {zip_path.name}")
                except Exception as e:
                    logger.error(f"上传异常: {zip_path.name} - {str(e)}")

        upload_time = time.time() - upload_start
        total_failed = (
            len(unexist_data) + len(failed_keys) + (len(zip_files) - len(uploaded_zips))
        )

        return (
            delivery_dir,
            taskid_map,
            success_count,
            total_failed,
            uploaded_zips,
            download_time,
            upload_time,
        )

    def generate_delivery_info(
        self,
        delivery_id: str,
        taskid_map: Dict,
        uploaded_zips: List[Tuple],
        download_time: float,
        upload_time: float,
        total_count: int,
        failed_count: int,
    ) -> Dict:
        """生成交付信息"""
        zip_list = []
        for taskid, dst_key, cdn_url, size, zip_name, session_count in uploaded_zips:
            zip_list.append(
                {
                    "taskid": taskid,
                    "filename": f"{zip_name}.zip",
                    "name": self.task_info.get(taskid, taskid),
                    "cdn_url": cdn_url,
                    "size_mb": round(size / 1024 / 1024, 2),
                    "session_count": session_count,
                    "file_count": sum(
                        len(files) for files in taskid_map.get(taskid, {}).values()
                    ),
                }
            )

        return {
            "success": True,
            "delivery_id": delivery_id,
            "download_time_sec": round(download_time, 2),
            "upload_time_sec": round(upload_time, 2),
            "total_time_sec": round(download_time + upload_time, 2),
            "total_files": total_count,
            "success_files": total_count - failed_count,
            "failed_count": failed_count,
            "zip_packages": zip_list,
            "total_packages": len(zip_list),
            "package_total_size_mb": round(sum(z["size_mb"] for z in zip_list), 2),
            "local_cleaned": False,
        }

    def process_delivery(self, folder_paths: List[str], delivery_id: str) -> Dict:
        """完整交付流程"""
        logger.info(f"\n========== 开始处理交付单：{delivery_id} ==========")

        (
            delivery_dir,
            taskid_map,
            success_count,
            failed_count,
            uploaded_zips,
            download_time,
            upload_time,
        ) = self.batch_process_folders(folder_paths, delivery_id)

        delivery_info = self.generate_delivery_info(
            delivery_id=delivery_id,
            taskid_map=taskid_map,
            uploaded_zips=uploaded_zips,
            download_time=download_time,
            upload_time=upload_time,
            total_count=success_count + failed_count,
            failed_count=failed_count,
        )

        # 清理
        if self.auto_cleanup and uploaded_zips and failed_count == 0:
            cleanup_success = self._cleanup_local_dir(delivery_dir, delivery_id)
            delivery_info["local_cleaned"] = cleanup_success
        else:
            delivery_info["local_cleaned"] = False
            if not self.auto_cleanup:
                delivery_info["local_path"] = str(delivery_dir)

        # 输出结果
        logger.info("\n🎉 交付完成！")
        logger.info(f"   交付单号：{delivery_id}")
        logger.info(
            f"   处理文件：{delivery_info['success_files']}/{delivery_info['total_files']}"
        )
        logger.info(f"   生成压缩包：{delivery_info['total_packages']}个")
        logger.info(f"   总大小：{delivery_info['package_total_size_mb']:.1f}MB")
        logger.info(f"   总耗时：{delivery_info['total_time_sec']:.1f}秒")

        if delivery_info["local_cleaned"]:
            logger.info("   本地清理：✅ 已清理")
        else:
            logger.info("   本地清理：❌ 保留")

        logger.info("   下载链接：")
        for zip_info in delivery_info["zip_packages"]:
            name_display = (
                f" ({zip_info['name']})"
                if zip_info["name"] != zip_info["taskid"]
                else ""
            )
            logger.info(
                f"      {zip_info['filename']}{name_display}: {zip_info['cdn_url']}"
            )

        return delivery_info


def tos_delivery2(
    delivery_id: str,
    session_path_list: List[str],
    task_info_list: Optional[List[Dict]] = None,
    auto_cleanup: bool = True,
) -> Dict:
    """
    执行交付任务

    Args:
        delivery_id: 交付单号
        session_path_list: session路径列表
        task_info_list: 任务信息 [{"out_task_id": "taskid", "name": "显示名称"}, ...]
        auto_cleanup: 是否自动清理本地目录
    """
    try:
        task_info = {}
        if task_info_list:
            for item in task_info_list:
                if "out_task_id" in item:
                    task_info[item["out_task_id"]] = item.get(
                        "name", item["out_task_id"]
                    )

        util = TOSDeliveryUtil(
            access_key=settings.tos_ak,
            secret_key=settings.tos_sk,
            src_bucket=settings.tos_src_bucket,
            distribute_bucket=settings.tos_dis_bucket,
            cdn_domain=settings.tos_cdn,
            region=settings.tos_region,
            endpoint=settings.tos_endpoint,
            download_workers=50,
            upload_workers=20,
            auto_cleanup=auto_cleanup,
            task_info=task_info,
        )
        return util.process_delivery(session_path_list, delivery_id)
    except Exception as e:
        logger.exception("交付处理异常")
        return {"success": False, "msg": str(e), "local_cleaned": False}


# ==================== 运行示例 ====================
# if __name__ == "__main__":
#     DELIVERY_ID = "DEL20260305005"
#     FOLDER_PATHS = [
#         "all_raw_data/20260210/task_20260209K039_Add_water_to_the_small_bowl_2/background_01/multi_sessions_20260210_091401/session_010",
#         "all_raw_data/20260129/task_20250128O023_Transfer_and_align_the_water_cup/background_01/multi_sessions_20260129_090045/session_002",
#     ]
#     TASK_INFO = [
#         {"out_task_id": "20260209K039", "name": "加水任务"},
#         {"out_task_id": "20250128O023", "name": "对齐水杯"},
#     ]
#     result = tos_delivery(DELIVERY_ID, FOLDER_PATHS, task_info_list=TASK_INFO, auto_cleanup=True)
#     print(result)
