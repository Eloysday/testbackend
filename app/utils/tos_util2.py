import os
import time
import re
import shutil
import zipfile
import uuid
import hashlib  # 新增：MD5计算
from typing import Callable, List, Optional, Dict, Tuple, Set
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import tos
from tos.exceptions import TosClientError
import traceback
from app.core.logging_config import logger
import asyncio
from tos.enum import HttpMethodType
from app.schemas.data_query_schema import (
    DataQueryExportTaskAcceptedResponse,
)
from app.schemas.tos_config_schema import TOSConfigSecretResolved

LOCAL_WORK_DIR = Path("/data/delivery")
LOCAL_WORK_DIR.mkdir(parents=True, exist_ok=True)

MULTIPART_UPLOAD_THRESHOLD = 100 * 1024 * 1024
MULTIPART_UPLOAD_PART_SIZE = 32 * 1024 * 1024
MULTIPART_UPLOAD_TASK_NUM = 3
DELIVERY_ALLOWED_FILENAMES = {
    "clamp_data_tum.txt",
    "merged_trajectory.txt",
    "timestamps.csv",
    "video.mp4",
}
WINDOWS_RESERVED_FILENAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
MAX_DELIVERY_ZIP_BASENAME_BYTES = 180


class TOSDeliveryUtil:
    """
    火山TOS交付工具（支持目录重命名和删除）
    """

    def __init__(
        self,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        endpoint: str = "",
        endpoint_public: str = "",
        region: str = "",
        src_bucket: str = "",
        distribute_bucket: str = "",
        cdn_domain: str = "",
        distribute_prefix: str = "delivery",
        download_workers: int = 50,
        upload_workers: int = 20,
        manage_workers: int = 50,  # 新增：管理操作并发数（重命名/删除）
        auto_cleanup: bool = True,
        task_info: Optional[Dict[str, str]] = None,
        task_result_callback: Optional[Callable[[Dict], None]] = None,
        session_taskid_map: Optional[Dict[str, str]] = None,
    ):
        self.ak = access_key or os.getenv("TOS_AK")
        self.sk = secret_key or os.getenv("TOS_SK")
        self.region = region
        self.endpoint = endpoint
        self.endpoint_public = endpoint_public
        self.src_bucket = src_bucket
        self.distribute_bucket = distribute_bucket
        self.cdn_domain = cdn_domain
        self.distribute_prefix = distribute_prefix.strip().strip("/")
        self.download_workers = download_workers
        self.upload_workers = upload_workers
        self.manage_workers = manage_workers  # 管理操作并发
        self.auto_cleanup = auto_cleanup
        self.task_info = task_info or {}
        self.task_result_callback = task_result_callback
        self.session_taskid_map = {
            key.rstrip("/"): value for key, value in (session_taskid_map or {}).items()
        }

        self._validate_config()
        self.client = self._init_tos_client()
        self.presign_client = self._init_tos_client(
            self.endpoint_public or self.endpoint
        )

    def _validate_config(self) -> None:
        if not all([self.ak, self.sk, self.distribute_bucket, self.cdn_domain]):
            raise ValueError("配置不完整！请确保AK/SK、分发桶、CDN域名已配置")

    def _init_tos_client(self, endpoint: Optional[str] = None) -> tos.TosClientV2:
        try:
            return tos.TosClientV2(
                ak=self.ak,
                sk=self.sk,
                region=self.region,
                endpoint=endpoint or self.endpoint,
            )
        except TosClientError as e:
            raise RuntimeError(f"TOS客户端初始化失败：{str(e)}")

    def _calculate_md5(self, text: str) -> str:
        """计算字符串的MD5值（小写）"""
        return hashlib.md5(text.encode("utf-8")).hexdigest().lower()

    def _delivery_prefix(self, suffix: str) -> str:
        return f"{self.distribute_prefix}/{suffix.strip('/')}/"

    def _extract_taskid(self, session_path: str) -> str:
        """从路径中提取taskid"""
        # 新任务ID会带租户代号后缀，例如 task_20260428H138Aa_LUMOSSZ_xxx。
        # 先按带后缀的格式提取，避免被旧规则截断成 20260428H138Aa。
        match = re.search(r"task_([A-Za-z0-9]+_[A-Z0-9]{2,15})(?:/|_)", session_path)
        if match:
            return match.group(1)
        match = re.search(r"task_([A-Za-z0-9]+)_[^/]+", session_path)
        if match:
            return match.group(1)
        match = re.search(r"task_([A-Za-z0-9]+)(?:/|_)", session_path)
        if match:
            return match.group(1)
        raise ValueError(f"无法从路径 {session_path} 中提取taskid")

    def _resolve_taskid_for_session(self, session_path: str) -> str:
        mapped_taskid = self.session_taskid_map.get(session_path.rstrip("/"))
        if mapped_taskid:
            return mapped_taskid
        return self._extract_taskid(session_path)

    def _generate_random_id(self) -> str:
        """生成8位随机字符串"""
        return uuid.uuid4().hex[:8]

    def _sanitize_zip_basename(self, raw_name: str, taskid: str) -> Tuple[str, bool]:
        """将商品名转换为安全的zip文件基础名（不含扩展名）。"""
        name = str(raw_name or "").strip()
        original_name = name
        name = re.sub(r"[\x00-\x1f\x7f]+", "_", name)
        name = re.sub(r'[<>:"/\\|?*]+', "_", name)
        name = re.sub(r"\s+", " ", name)
        name = re.sub(r"_+", "_", name)
        name = name.strip(" ._-")
        if not name:
            name = taskid

        # 避免 Windows 保留名，以及纯点号等跨平台问题。
        if name.upper() in WINDOWS_RESERVED_FILENAMES or not name.strip("."):
            name = f"{taskid}_{name}"

        safe_taskid = re.sub(r"[^A-Za-z0-9._-]+", "_", str(taskid or "")).strip("._-")
        safe_taskid = safe_taskid or self._calculate_md5(str(taskid))[:8]
        suffix = safe_taskid
        max_name_bytes = MAX_DELIVERY_ZIP_BASENAME_BYTES - len(suffix) - 1
        while len(name.encode("utf-8")) > max_name_bytes:
            name = name[:-1].rstrip(" ._-")
        if not name:
            name = taskid

        if name == safe_taskid:
            return name, name != original_name
        return f"{name}_{suffix}", name != original_name

    def _get_zip_filename(self, taskid: str, used_names: Set[str]) -> str:
        """生成zip文件名（不含扩展名）"""
        display_name = self.task_info.get(taskid, taskid)
        base_name, sanitized = self._sanitize_zip_basename(display_name, taskid)
        if sanitized:
            logger.info(
                f"交付zip文件名已安全化: taskid={taskid} raw={display_name!r} safe={base_name!r}"
            )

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

    # ==================== 原有下载打包方法 ====================

    def _download_single_file(
        self,
        taskid: str,
        random_id: str,
        src_key: str,
        session_path: str,
        delivery_dir: Path,
    ) -> Tuple[bool, str]:
        """下载单个文件，保留session内部目录结构"""
        local_file_path = None
        try:
            # 计算相对路径（去掉session_path前缀）
            if src_key.startswith(session_path):
                relative_path = src_key[len(session_path) :].lstrip("/")
            else:
                relative_path = os.path.basename(src_key)
                logger.warning(f"路径前缀不匹配，使用文件名: {src_key}")

            local_file_path = delivery_dir / taskid / random_id / relative_path
            local_file_path.parent.mkdir(parents=True, exist_ok=True)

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
                except Exception as e:
                    pass
            return False, str(e)

    def _upload_single_zip(self, zip_path: Path, dst_key: str) -> Tuple[bool, str]:
        """上传单个zip文件"""
        try:
            file_size = zip_path.stat().st_size
            if file_size >= MULTIPART_UPLOAD_THRESHOLD:
                checkpoint_file = (
                    f"{zip_path}."
                    f"{hashlib.md5(f'{self.distribute_bucket}:{dst_key}'.encode()).hexdigest()}.upload"
                )
                logger.info(
                    "交付zip分片上传开始: "
                    f"bucket={self.distribute_bucket} object_key={dst_key} "
                    f"size_bytes={file_size} part_size={MULTIPART_UPLOAD_PART_SIZE} "
                    f"task_num={MULTIPART_UPLOAD_TASK_NUM}"
                )
                try:
                    self.client.upload_file(
                        self.distribute_bucket,
                        dst_key,
                        str(zip_path),
                        task_num=MULTIPART_UPLOAD_TASK_NUM,
                        part_size=MULTIPART_UPLOAD_PART_SIZE,
                        enable_checkpoint=True,
                        checkpoint_file=checkpoint_file,
                    )
                except TypeError:
                    logger.warning(
                        "当前 TOS SDK 不支持 upload_file 的 checkpoint_file 参数，"
                        "交付zip回退为无 checkpoint 分片上传"
                    )
                    self.client.upload_file(
                        self.distribute_bucket,
                        dst_key,
                        str(zip_path),
                        task_num=MULTIPART_UPLOAD_TASK_NUM,
                        part_size=MULTIPART_UPLOAD_PART_SIZE,
                        enable_checkpoint=True,
                    )
                finally:
                    try:
                        os.remove(checkpoint_file)
                    except FileNotFoundError:
                        pass
                logger.info(f"交付zip分片上传完成: {dst_key}")
            else:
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

            # 交付包主要是 mp4 等已压缩文件，继续 DEFLATED 基本不省空间但非常耗 CPU。
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zipf:
                for random_dir in task_dir.iterdir():
                    if random_dir.is_dir():
                        for file_path in random_dir.rglob("*"):
                            if file_path.is_file():
                                arcname = f"{taskid}/{random_dir.name}/{file_path.relative_to(random_dir)}"
                                zipf.write(file_path, arcname)

            original_size = sum(
                f.stat().st_size for f in task_dir.rglob("*") if f.is_file()
            )
            zip_size = zip_path.stat().st_size

            logger.info(
                f"✅ 打包完成 {zip_filename} | 原大小: {original_size / 1024 / 1024:.1f}MB "
                f"| zip大小: {zip_size / 1024 / 1024:.1f}MB | 模式: 仅打包不压缩"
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

    def _cleanup_task_local_files(
        self, delivery_dir: Path, taskid: str, zip_path: Optional[Path] = None
    ) -> None:
        """清理单个任务的本地原始文件和zip包。"""
        try:
            delivery_root = delivery_dir.resolve()
            task_dir = (delivery_dir / taskid).resolve()

            if task_dir.exists():
                task_dir.relative_to(delivery_root)
                shutil.rmtree(task_dir)
                logger.info(f"🧹 已清理任务原始数据: {task_dir}")

            if zip_path:
                resolved_zip = zip_path.resolve()
                if resolved_zip.exists():
                    resolved_zip.relative_to(delivery_root)
                    resolved_zip.unlink()
                    logger.info(f"🧹 已清理任务zip包: {resolved_zip}")
        except ValueError:
            logger.error(
                f"任务清理路径安全检查失败: taskid={taskid}, zip_path={zip_path}"
            )
        except Exception as e:
            logger.warning(f"任务本地文件清理失败: taskid={taskid}, error={e}")

    def _notify_task_result(self, result: Dict) -> None:
        """通知上层持久化单个任务包结果。"""
        if not self.task_result_callback:
            return
        try:
            self.task_result_callback(result)
        except Exception as e:
            logger.error(
                f"交付任务结果回调失败: taskid={result.get('taskid')} error={e}"
            )

    # ==================== 新增：重命名和删除功能 ====================

    def rename_delivery(self, delivery_id: str) -> Dict:
        """
        将 <distribute_prefix>/<delivery_id> 重命名为 <distribute_prefix>/<MD5(delivery_id)>
        实现方式：复制到新位置 → 删除原文件
        """
        old_prefix = self._delivery_prefix(delivery_id)
        md5_hash = self._calculate_md5(delivery_id)
        new_prefix = self._delivery_prefix(md5_hash)

        logger.info(f"🔄 开始重命名: {old_prefix} → {new_prefix}")

        # 1. 列出源目录所有对象
        objects = self._list_all_objects(self.distribute_bucket, old_prefix)
        if not objects:
            return {
                "success": False,
                "msg": f"源目录不存在或为空: {old_prefix}",
                "delivery_id": delivery_id,
            }

        total = len(objects)
        logger.info(f"📋 发现 {total} 个文件需要重命名")

        # 2. 并发复制到新位置
        copied = 0
        copy_failed = []

        logger.info(f"⬆️ 开始复制到新位置: {new_prefix}")
        with ThreadPoolExecutor(max_workers=self.manage_workers) as executor:
            future_to_key = {}
            for obj in objects:
                old_key = obj.key
                new_key = old_key.replace(old_prefix, new_prefix, 1)
                future = executor.submit(
                    self.client.copy_object,
                    self.distribute_bucket,
                    new_key,
                    src_bucket=self.distribute_bucket,
                    src_key=old_key,
                )
                future_to_key[future] = (old_key, new_key)

            for future in as_completed(future_to_key):
                old_key, new_key = future_to_key[future]
                try:
                    future.result()
                    copied += 1
                    if copied % 100 == 0 or copied == total:
                        logger.info(
                            f"📤 复制进度: {copied}/{total} ({copied / total * 100:.1f}%)"
                        )
                except Exception as e:
                    copy_failed.append((old_key, new_key))
                    logger.error(f"复制失败 {old_key} → {new_key}: {str(e)}")

        if copy_failed:
            logger.error(f"❌ 复制阶段失败 {len(copy_failed)} 个文件，重命名操作已中止")
            return {
                "success": False,
                "msg": f"复制失败 {len(copy_failed)} 个文件",
                "delivery_id": delivery_id,
                "old_prefix": old_prefix,
                "new_prefix": new_prefix,
                "total": total,
                "copied": copied,
                "failed": len(copy_failed),
            }

        # 3. 复制成功后，删除原文件
        deleted = 0
        delete_failed = []

        logger.info("🗑️ 复制完成，开始删除原文件")
        with ThreadPoolExecutor(max_workers=self.manage_workers) as executor:
            future_to_key = {}
            for obj in objects:
                future = executor.submit(
                    self.client.delete_object, self.distribute_bucket, obj.key
                )
                future_to_key[future] = obj.key

            for future in as_completed(future_to_key):
                key = future_to_key[future]
                try:
                    future.result()
                    deleted += 1
                except Exception as e:
                    delete_failed.append(key)
                    logger.error(f"删除失败 {key}: {str(e)}")

        logger.info(f"✅ 重命名完成: {copied} 个文件已移动")

        return {
            "success": len(delete_failed) == 0,
            "delivery_id": delivery_id,
            "old_prefix": old_prefix,
            "new_prefix": new_prefix,
            "md5_hash": md5_hash,
            "total": total,
            "copied": copied,
            "deleted": deleted,
            "copy_failed": len(copy_failed),
            "delete_failed": len(delete_failed),
            "cdn_url": f"{self.cdn_domain}/{new_prefix.lstrip('/')}",
        }

    def delete_renamed_delivery(self, delivery_id: str) -> Dict:
        """
        删除 <distribute_prefix>/<MD5(delivery_id)> 目录
        """
        md5_hash = self._calculate_md5(delivery_id)
        prefix = self._delivery_prefix(md5_hash)

        logger.info(f"🗑️ 开始删除目录: {prefix}")

        # 1. 列出所有对象
        objects = self._list_all_objects(self.distribute_bucket, prefix)
        if not objects:
            logger.info(f"目录不存在或已为空: {prefix}")
            return {
                "success": True,
                "msg": "目录不存在或已为空",
                "delivery_id": delivery_id,
                "prefix": prefix,
                "deleted": 0,
            }

        total = len(objects)
        logger.info(f"📋 发现 {total} 个文件需要删除")

        # 2. 并发删除
        deleted = 0
        failed = []

        with ThreadPoolExecutor(max_workers=self.manage_workers) as executor:
            future_to_key = {}
            for obj in objects:
                future = executor.submit(
                    self.client.delete_object, self.distribute_bucket, obj.key
                )
                future_to_key[future] = obj.key

            completed = 0
            for future in as_completed(future_to_key):
                key = future_to_key[future]
                try:
                    future.result()
                    deleted += 1
                except Exception as e:
                    failed.append(key)
                    logger.error(f"删除失败 {key}: {str(e)}")

                completed += 1
                if completed % 100 == 0 or completed == total:
                    logger.info(
                        f"🗑️ 删除进度: {completed}/{total} ({completed / total * 100:.1f}%)"
                    )

        logger.info(f"✅ 删除完成: {deleted}/{total} 个文件")

        return {
            "success": len(failed) == 0,
            "delivery_id": delivery_id,
            "prefix": prefix,
            "md5_hash": md5_hash,
            "total": total,
            "deleted": deleted,
            "failed": len(failed),
            "failed_keys": failed[:10] if failed else [],  # 只显示前10个失败key
        }

    # ==================== 原有批量处理方法 ====================

    def batch_process_folders(
        self, folder_paths: List[str], delivery_id: str
    ) -> Tuple[Path, Dict, int, int, List[Tuple], List[Tuple], float, float]:
        """批量处理流程：按任务下载、打包、上传，完成后及时释放本地空间。"""
        if not folder_paths:
            raise ValueError("文件夹路径列表不能为空")

        delivery_dir = LOCAL_WORK_DIR / delivery_id
        if delivery_dir.exists():
            shutil.rmtree(delivery_dir)
        delivery_dir.mkdir(parents=True, exist_ok=True)

        download_tasks_by_task = {}
        taskid_map = {}
        unexist_data = []

        logger.info(f"🔍 开始扫描 {len(folder_paths)} 个文件夹...")

        for folder in folder_paths:
            folder = folder.rstrip("/") + "/"
            try:
                current_taskid = self._resolve_taskid_for_session(folder)
            except ValueError:
                logger.error(f"无法解析taskid: {folder}")
                unexist_data.append(folder)
                continue

            objects = [
                obj
                for obj in self._list_all_objects(self.src_bucket, folder)
                if Path(obj.key).name in DELIVERY_ALLOWED_FILENAMES
            ]
            if not objects:
                unexist_data.append(folder)
                logger.error(f"{folder} 白名单文件数据找不到")
                continue

            random_id = self._generate_random_id()

            if current_taskid not in taskid_map:
                taskid_map[current_taskid] = {}
                download_tasks_by_task[current_taskid] = []
            taskid_map[current_taskid][random_id] = []

            display_name = self.task_info.get(current_taskid, current_taskid)
            logger.info(
                f"   📁 {current_taskid}({display_name})/{random_id} ← {folder}"
            )

            for obj in objects:
                download_tasks_by_task[current_taskid].append(
                    (random_id, obj.key, folder)
                )
                taskid_map[current_taskid][random_id].append(obj.key)

        if not download_tasks_by_task:
            raise RuntimeError("无可用文件进行处理")

        total_files = sum(len(tasks) for tasks in download_tasks_by_task.values())
        logger.info(f"📋 扫描完成：{total_files}个文件，{len(taskid_map)}个taskid")

        success_count = 0
        failed_keys = []
        uploaded_zips = []
        failed_zips = []
        download_time = 0.0
        upload_time = 0.0
        used_names = set()
        processed_files = 0
        task_count = len(download_tasks_by_task)

        for task_index, (taskid, task_download_tasks) in enumerate(
            download_tasks_by_task.items(), start=1
        ):
            display_name = self.task_info.get(taskid, taskid)
            logger.info(
                f"🚚 开始处理任务 {task_index}/{task_count}: "
                f"{taskid}({display_name}) file_count={len(task_download_tasks)}"
            )

            logger.info(f"⬇️ 开始下载任务 {taskid}：并发数 {self.download_workers}")
            task_download_start = time.time()
            task_success_count = 0

            with ThreadPoolExecutor(max_workers=self.download_workers) as executor:
                future_to_task = {
                    executor.submit(
                        self._download_single_file,
                        taskid,
                        random_id,
                        src_key,
                        session_path,
                        delivery_dir,
                    ): (random_id, src_key)
                    for random_id, src_key, session_path in task_download_tasks
                }

                completed = 0
                for future in as_completed(future_to_task):
                    _, src_key = future_to_task[future]
                    try:
                        success, msg = future.result()
                        if success:
                            success_count += 1
                            task_success_count += 1
                        else:
                            failed_keys.append(src_key)
                    except Exception:
                        failed_keys.append(src_key)

                    completed += 1
                    processed_files += 1
                    if completed % 100 == 0 or completed == len(task_download_tasks):
                        task_progress = (completed / len(task_download_tasks)) * 100
                        total_progress = (processed_files / total_files) * 100
                        logger.info(
                            f"📥 任务下载进度 {taskid}: "
                            f"{completed}/{len(task_download_tasks)} ({task_progress:.1f}%), "
                            f"总进度 {processed_files}/{total_files} ({total_progress:.1f}%)"
                        )

            task_download_time = time.time() - task_download_start
            download_time += task_download_time
            logger.info(
                f"✅ 任务下载完成 {taskid}: 成功 {task_success_count}/{len(task_download_tasks)}，"
                f"耗时 {task_download_time:.2f}秒"
            )

            zip_path = None
            try:
                logger.info(f"📦 开始打包任务 {taskid}")
                result = self._create_zip_for_taskid(delivery_dir, taskid, used_names)
                if not result:
                    failed_zips.append((taskid, "", 0, taskid, "打包失败"))
                    self._notify_task_result(
                        {
                            "success": False,
                            "taskid": taskid,
                            "filename": f"{taskid}.zip",
                            "zip_name": taskid,
                            "dst_key": "",
                            "size": 0,
                            "session_count": len(taskid_map.get(taskid, {})),
                            "file_count": sum(
                                len(files)
                                for files in taskid_map.get(taskid, {}).values()
                            ),
                            "error": "打包失败",
                        }
                    )
                    continue

                zip_path, zip_name = result
                dst_key = f"{self.distribute_prefix}/{delivery_id}/{zip_path.name}"
                zip_size = zip_path.stat().st_size if zip_path.exists() else 0
                file_count = sum(
                    len(files) for files in taskid_map.get(taskid, {}).values()
                )

                logger.info(f"⬆️ 开始上传任务zip {taskid}: {zip_path.name}")
                task_upload_start = time.time()
                try:
                    success, msg = self._upload_single_zip(zip_path, dst_key)
                    upload_time += time.time() - task_upload_start
                    if success:
                        cdn_url = f"{self.cdn_domain}/{dst_key}"
                        uploaded_zips.append(
                            (
                                taskid,
                                dst_key,
                                cdn_url,
                                zip_size,
                                zip_name,
                                len(taskid_map[taskid]),
                            )
                        )
                        logger.info(f"✅ 上传成功: {zip_path.name}")
                        self._notify_task_result(
                            {
                                "success": True,
                                "taskid": taskid,
                                "filename": zip_path.name,
                                "zip_name": zip_name,
                                "dst_key": dst_key,
                                "cdn_url": cdn_url,
                                "size": zip_size,
                                "session_count": len(taskid_map[taskid]),
                                "file_count": file_count,
                            }
                        )
                    else:
                        failed_zips.append((taskid, dst_key, zip_size, zip_name, msg))
                        self._notify_task_result(
                            {
                                "success": False,
                                "taskid": taskid,
                                "filename": zip_path.name,
                                "zip_name": zip_name,
                                "dst_key": dst_key,
                                "size": zip_size,
                                "session_count": len(taskid_map[taskid]),
                                "file_count": file_count,
                                "error": msg,
                            }
                        )
                except Exception as e:
                    upload_time += time.time() - task_upload_start
                    failed_zips.append((taskid, dst_key, zip_size, zip_name, str(e)))
                    logger.error(f"上传异常: {zip_path.name} - {str(e)}")
                    self._notify_task_result(
                        {
                            "success": False,
                            "taskid": taskid,
                            "filename": zip_path.name,
                            "zip_name": zip_name,
                            "dst_key": dst_key,
                            "size": zip_size,
                            "session_count": len(taskid_map[taskid]),
                            "file_count": file_count,
                            "error": str(e),
                        }
                    )
            finally:
                if self.auto_cleanup:
                    self._cleanup_task_local_files(delivery_dir, taskid, zip_path)

        total_failed = len(unexist_data) + len(failed_keys) + len(failed_zips)

        return (
            delivery_dir,
            taskid_map,
            success_count,
            total_failed,
            uploaded_zips,
            failed_zips,
            download_time,
            upload_time,
        )

    def generate_delivery_info(
        self,
        delivery_id: str,
        taskid_map: Dict,
        uploaded_zips: List[Tuple],
        failed_zips: List[Tuple],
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
        failed_list = []
        for taskid, dst_key, size, zip_name, error in failed_zips:
            failed_list.append(
                {
                    "taskid": taskid,
                    "filename": f"{zip_name}.zip",
                    "name": self.task_info.get(taskid, taskid),
                    "size_mb": round(size / 1024 / 1024, 2),
                    "error": error,
                    "object_key": dst_key,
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
            "failed_packages": failed_list,
            "total_packages": len(zip_list),
            "failed_package_count": len(failed_list),
            "package_total_size_mb": round(sum(z["size_mb"] for z in zip_list), 2),
            "local_cleaned": False,
        }

    def process_delivery(self, folder_paths: List[str], delivery_id: str) -> Dict:
        """完整交付流程（原有逻辑）"""
        logger.info(f"\n========== 开始处理交付单：{delivery_id} ==========")

        (
            delivery_dir,
            taskid_map,
            success_count,
            failed_count,
            uploaded_zips,
            failed_zips,
            download_time,
            upload_time,
        ) = self.batch_process_folders(folder_paths, delivery_id)

        delivery_info = self.generate_delivery_info(
            delivery_id=delivery_id,
            taskid_map=taskid_map,
            uploaded_zips=uploaded_zips,
            failed_zips=failed_zips,
            download_time=download_time,
            upload_time=upload_time,
            total_count=success_count + failed_count,
            failed_count=failed_count,
        )

        if self.auto_cleanup:
            cleanup_success = self._cleanup_local_dir(delivery_dir, delivery_id)
            delivery_info["local_cleaned"] = cleanup_success
        else:
            delivery_info["local_cleaned"] = False
            delivery_info["local_path"] = str(delivery_dir)

        # 输出结果
        logger.info("\n🎉 交付完成！")
        logger.info(f"   交付单号：{delivery_id}")
        logger.info(
            f"   处理文件：{delivery_info['success_files']}/{delivery_info['total_files']}"
        )
        logger.info(f"   生成压缩包：{delivery_info['total_packages']}个")
        logger.info(f"   总大小：{delivery_info['package_total_size_mb']:.1f}MB")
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

    def _find_hand_videos(self, session_path: str) -> Dict[str, str]:
        """
        查找视频文件。
        优先匹配双手目录:
        - session_path/left_hand_*/RGB_Images/*.mp4
        - session_path/right_hand_*/RGB_Images/*.mp4
        若未命中，则兼容单手目录:
        - session_path/RGB_Images/*.mp4

        返回: {"left": "key", "right": "key"} 或其中之一
        """
        videos = {}
        session_prefix = session_path.rstrip("/") + "/"

        for hand in ["left_hand", "right_hand"]:
            hand_prefix = f"{session_prefix}{hand}_"
            try:
                resp = self.client.list_objects(
                    bucket=self.src_bucket,
                    prefix=hand_prefix,
                    max_keys=1000,
                    delimiter="",
                )

                for obj in resp.contents:
                    if "RGB_Images/" in obj.key and obj.key.endswith(".mp4"):
                        videos[hand.replace("_hand", "")] = obj.key
                        logger.info(f"发现视频: {hand} -> {obj.key}")
                        break

            except Exception as e:
                logger.warning(f"查找{hand}视频失败: {e}")

        if videos:
            return videos

        # 兼容单手任务：视频直接位于 session_path/RGB_Images 下
        single_prefix = f"{session_prefix}RGB_Images/"
        try:
            resp = self.client.list_objects(
                bucket=self.src_bucket,
                prefix=single_prefix,
                max_keys=1000,
                delimiter="",
            )
            for obj in resp.contents:
                if not obj.key.endswith(".mp4"):
                    continue
                key_lower = obj.key.lower()
                if "right" in key_lower:
                    videos["right"] = obj.key
                    logger.info(f"发现单手视频(按right识别): {obj.key}")
                elif "left" in key_lower:
                    videos["left"] = obj.key
                    logger.info(f"发现单手视频(按left识别): {obj.key}")
                elif "left" not in videos:
                    # 单手历史数据通常只有一个视频，默认映射到 left
                    videos["left"] = obj.key
                    logger.info(f"发现单手视频(默认left): {obj.key}")

                if "left" in videos and "right" in videos:
                    break
        except Exception as e:
            logger.warning(f"查找单手视频失败: {e}")

        return videos

    async def _transcode_video(self, input_path: Path, output_path: Path) -> bool:
        """
        使用FFmpeg转码视频
        参数: H.264视频编码, AAC音频编码, fast预设, crf 23
        """
        cmd = [
            "ffmpeg",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-y",
            str(output_path),
            "-loglevel",
            "error",
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                logger.error(f"FFmpeg 转码失败: {stderr.decode()}")
                return False

            logger.info(f"转码成功: {output_path.name}")
            return True

        except Exception as e:
            logger.error(f"转码过程异常: {e}")
            return False

    def _generate_presigned_url(
        self, bucket: str, key: str, expiration: int = 3600
    ) -> str:
        """生成签名URL（默认1小时有效期）"""
        try:
            url = self.presign_client.pre_signed_url(
                HttpMethodType.Http_Method_Get, bucket=bucket, key=key, expires=600
            )
            return url.signed_url
        except Exception as e:
            logger.error(f"生成签名URL失败 {key}: {e}")
            return ""

    async def transcode_hand_videos_async(
        self, data_id: str, session_path: str
    ) -> Dict:
        """
        视频转码（纯异步版本，适配FastAPI）
        """

        work_dir = LOCAL_WORK_DIR / f"transcode_{data_id}"
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 1. 检查缓存（非阻塞查询）
            existing_videos = []
            hands_to_process = []

            for hand in ["left", "right"]:
                dst_key = f"video/{data_id}_{hand}.mp4"
                try:
                    self.client.head_object(self.distribute_bucket, dst_key)
                    url = self._generate_presigned_url(self.distribute_bucket, dst_key)
                    existing_videos.append(
                        {
                            "hand": hand,
                            "filename": f"{data_id}_{hand}.mp4",
                            "presigned_url": url,
                            "cached": True,
                        }
                    )
                except Exception as e:
                    logger.error(f"检查缓存存在性时失败: {e}")
                    hands_to_process.append(hand)

            if not hands_to_process:
                return {
                    "success": True,
                    "videos": existing_videos,
                    "cached_count": len(existing_videos),
                }
            logger.info("缓存不存在，开始查找原视频")

            # 2. 查找源视频
            videos = self._find_hand_videos(session_path)
            if not videos:
                logger.warning(f"⚠️ 未找到任何原视频 | session_path={session_path}")
                # 如果有已缓存的视频，返回缓存结果
                if existing_videos:
                    return {
                        "success": True,
                        "videos": existing_videos,
                        "processed_count": 0,
                        "cached_count": len(existing_videos),
                        "msg": "未找到源视频，返回已缓存视频",
                    }
                else:
                    # 既没有缓存也没有源视频
                    return {
                        "success": False,
                        "session_path": session_path,
                        "videos": [],
                        "msg": f"未找到视频文件 | 路径: {session_path}",
                    }

            videos_to_process = {
                k: v for k, v in videos.items() if k in hands_to_process
            }

            # 3. 并发处理未缓存的视频
            tasks = []
            for hand_type, src_key in videos_to_process.items():
                task = self._process_single_video_async(
                    data_id, hand_type, src_key, work_dir
                )
                tasks.append(task)

            logger.info(f"🎬 开始视频转码 | data_id={data_id}")

            # 并行转码
            processed_results = await asyncio.gather(*tasks, return_exceptions=True)
            processed_videos = [r for r in processed_results if isinstance(r, dict)]

            # 合并结果
            all_videos = existing_videos + processed_videos
            return {
                "success": len(all_videos) > 0,
                "videos": all_videos,
                "total_count": len(all_videos),
                "processed_count": len(processed_videos),
                "cached_count": len(existing_videos),
            }
        finally:
            if work_dir.exists():
                shutil.rmtree(work_dir)

    async def _process_single_video_async(self, data_id, hand_type, src_key, work_dir):
        """处理单个视频（下载→转码→上传）"""
        temp_input = work_dir / f"original_{hand_type}.mp4"
        temp_output = work_dir / f"{data_id}_{hand_type}.mp4"
        dst_key = f"video/{data_id}_{hand_type}.mp4"

        try:
            # 下载（在线程池中执行同步IO）
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None, self._download_video_sync, src_key, temp_input
            )

            # 转码（异步）
            success = await self._transcode_video(temp_input, temp_output)
            if not success:
                return None

            # 上传（在线程池中执行同步IO）
            await loop.run_in_executor(
                None, self._upload_video_sync, temp_output, dst_key
            )

            # 生成URL
            url = self._generate_presigned_url(self.distribute_bucket, dst_key)

            # 清理
            for f in [temp_input, temp_output]:
                if f.exists():
                    await loop.run_in_executor(None, f.unlink)

            return {
                "hand": hand_type,
                "filename": f"{data_id}_{hand_type}.mp4",
                "presigned_url": url,
                "cached": False,
            }

        except Exception as e:
            logger.error(f"处理 {hand_type} 失败: {e}")
            return None

    def _download_video_sync(self, src_key, output_path):
        """同步下载（在线程池中运行）"""
        response = self.client.get_object(self.src_bucket, src_key)
        with open(output_path, "wb") as f:
            while True:
                chunk = response.read(8192)
                if not chunk:
                    break
                f.write(chunk)

    def _upload_video_sync(self, input_path, dst_key):
        """同步上传（在线程池中运行）"""
        with open(input_path, "rb") as f:
            self.client.put_object(self.distribute_bucket, dst_key, content=f)


# ==================== 对外接口函数 ====================


def tos_delivery2(
    delivery_id: str,
    session_path_list: List[str],
    tos_config: TOSConfigSecretResolved,
    task_info_list: Optional[List[Dict]] = None,
    auto_cleanup: bool = True,
    task_result_callback: Optional[Callable[[Dict], None]] = None,
    session_taskid_map: Optional[Dict[str, str]] = None,
) -> Dict:
    """
    标准交付流程：下载→打包→上传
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
            access_key=tos_config.tos_ak,
            secret_key=tos_config.tos_sk,
            src_bucket=tos_config.tos_src_bucket,
            distribute_bucket=tos_config.tos_dis_bucket,
            cdn_domain=tos_config.tos_cdn,
            region=tos_config.tos_region,
            endpoint=tos_config.tos_endpoint,
            distribute_prefix=tos_config.tos_dis_bucket_prefix,
            download_workers=50,
            upload_workers=20,
            auto_cleanup=auto_cleanup,
            task_info=task_info,
            task_result_callback=task_result_callback,
            session_taskid_map=session_taskid_map,
        )
        return util.process_delivery(session_path_list, delivery_id)
    except Exception as e:
        logger.exception("交付处理异常")
        return {"success": False, "msg": str(e), "local_cleaned": False}


def tos_rename_delivery(delivery_id: str, tos_config: TOSConfigSecretResolved) -> Dict:
    """
    重命名交付目录：将 <distribute_prefix>/<delivery_id> 重命名为 <distribute_prefix>/<MD5(delivery_id)>

    使用示例：
    result = tos_rename_delivery("DEL20260305005")
    # 成功后可通过 result['new_prefix'] 获取新路径
    """
    try:
        util = TOSDeliveryUtil(
            access_key=tos_config.tos_ak,
            secret_key=tos_config.tos_sk,
            distribute_bucket=tos_config.tos_dis_bucket,
            cdn_domain=tos_config.tos_cdn,
            region=tos_config.tos_region,
            endpoint=tos_config.tos_endpoint,
            distribute_prefix=tos_config.tos_dis_bucket_prefix,
            manage_workers=50,  # 管理操作并发数
        )
        return util.rename_delivery(delivery_id)
    except Exception as e:
        logger.exception("重命名交付目录异常")
        return {"success": False, "msg": str(e), "delivery_id": delivery_id}


def tos_delete_delivery(delivery_id: str, tos_config: TOSConfigSecretResolved) -> Dict:
    """
    删除已重命名的交付目录：删除 <distribute_prefix>/<MD5(delivery_id)>

    使用示例：
    result = tos_delete_renamed_delivery("DEL20260305005")
    """
    try:
        util = TOSDeliveryUtil(
            access_key=tos_config.tos_ak,
            secret_key=tos_config.tos_sk,
            distribute_bucket=tos_config.tos_dis_bucket,
            cdn_domain=tos_config.tos_cdn,
            region=tos_config.tos_region,
            endpoint=tos_config.tos_endpoint,
            distribute_prefix=tos_config.tos_dis_bucket_prefix,
            manage_workers=50,
        )
        return util.delete_renamed_delivery(delivery_id)
    except Exception as e:
        logger.exception("删除交付目录异常")
        return {"success": False, "msg": str(e), "delivery_id": delivery_id}


async def tos_transcode_hand_videos_async(
    data_id: str,
    session_path: str,
    tos_config: TOSConfigSecretResolved,
) -> Dict:
    """
    视频转码对外接口（带缓存检查）
    如果目标文件已存在，直接返回访问链接，跳过转码
    """
    try:
        util = TOSDeliveryUtil(
            access_key=tos_config.tos_ak,
            secret_key=tos_config.tos_sk,
            src_bucket=tos_config.tos_src_bucket,
            distribute_bucket=tos_config.tos_dis_bucket,
            cdn_domain=tos_config.tos_cdn,
            region=tos_config.tos_region,
            endpoint=tos_config.tos_endpoint,
            endpoint_public=tos_config.tos_endpoint_public,
            distribute_prefix=tos_config.tos_dis_bucket_prefix,
        )
        return await util.transcode_hand_videos_async(data_id, session_path)
    except Exception as e:
        logger.error(traceback.format_exc())
        return {"success": False, "msg": str(e)}


def build_public_query_export_target(
    tos_config: TOSConfigSecretResolved,
) -> DataQueryExportTaskAcceptedResponse:
    now = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    day = time.strftime("%Y%m%d", time.gmtime())
    bucket = tos_config.tos_dis_bucket
    object_key = (
        f"{tos_config.tos_dis_bucket_prefix.strip('/')}/query_public_exports/"
        f"{day}/query_public_{now}_{uuid.uuid4().hex}.jsonl"
    )

    download_url = None
    if tos_config.tos_cdn and bucket == tos_config.tos_dis_bucket:
        download_url = f"{tos_config.tos_cdn.rstrip('/')}/{object_key}"
    elif tos_config.tos_endpoint_public:
        download_url = (
            f"{tos_config.tos_endpoint_public.rstrip('/')}/{bucket}/{object_key}"
        )
    return DataQueryExportTaskAcceptedResponse(
        record_id="",
        status="PENDING",
        bucket=bucket,
        object_key=object_key,
        tos_uri=f"tos://{bucket}/{object_key}",
        download_url=download_url,
        file_format="jsonl",
        message="导出任务已受理，请稍后前往返回地址下载结果文件",
    )


def upload_local_file_to_tos(
    local_path: str,
    bucket: str,
    object_key: str,
    tos_config: TOSConfigSecretResolved,
    content_type: str = "application/octet-stream",
) -> None:
    client = tos.TosClientV2(
        ak=tos_config.tos_ak,
        sk=tos_config.tos_sk,
        region=tos_config.tos_region,
        endpoint=tos_config.tos_endpoint,
    )
    file_size = os.path.getsize(local_path)
    if file_size >= MULTIPART_UPLOAD_THRESHOLD:
        checkpoint_file = f"{local_path}.{hashlib.md5(f'{bucket}:{object_key}'.encode()).hexdigest()}.upload"
        try:
            logger.info(
                "TOS 分片上传开始: "
                f"bucket={bucket} object_key={object_key} size_bytes={file_size} "
                f"part_size={MULTIPART_UPLOAD_PART_SIZE} task_num={MULTIPART_UPLOAD_TASK_NUM}"
            )
            client.upload_file(
                bucket,
                object_key,
                local_path,
                task_num=MULTIPART_UPLOAD_TASK_NUM,
                part_size=MULTIPART_UPLOAD_PART_SIZE,
                enable_checkpoint=True,
                checkpoint_file=checkpoint_file,
            )
            try:
                os.remove(checkpoint_file)
            except FileNotFoundError:
                pass
            return
        except TypeError:
            logger.warning(
                "当前 TOS SDK 不支持 upload_file 的 checkpoint 参数，回退为无 checkpoint 分片上传"
            )
            client.upload_file(
                bucket,
                object_key,
                local_path,
                task_num=MULTIPART_UPLOAD_TASK_NUM,
                part_size=MULTIPART_UPLOAD_PART_SIZE,
                enable_checkpoint=True,
            )
            return
        except AttributeError:
            logger.warning("当前 TOS SDK 不支持 upload_file，回退为 put_object 直传")
        except Exception:
            logger.exception("TOS 分片上传失败，回退为 put_object 直传")

    with open(local_path, "rb") as f:
        client.put_object(
            bucket,
            object_key,
            content=f,
            content_type=content_type,
        )
