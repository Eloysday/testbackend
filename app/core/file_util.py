import uuid
from pathlib import Path
from fastapi import UploadFile
import asyncio
import tempfile

VIDEO_STORAGE_DIR = Path("/code/uploaded_videos")
IMAGE_STORAGE_DIR = Path("/code/uploaded_images")


def ensure_directory_exists(path: Path):
    path.mkdir(parents=True, exist_ok=True)


async def save_video_file_to_storage(file: UploadFile) -> str:
    ensure_directory_exists(VIDEO_STORAGE_DIR)
    unique_filename = f"video_{uuid.uuid4()}.mp4"  # 确保最终扩展名是 .mp4
    final_path = VIDEO_STORAGE_DIR / unique_filename

    with tempfile.NamedTemporaryFile(delete=False, suffix=file.filename) as temp_file:
        temp_path = Path(temp_file.name)
        content = await file.read()
        temp_file.write(content)

    try:
        # 构建 ffmpeg 命令
        # -i: 输入文件
        # -c:v libx264: 使用 H.264 视频编码器
        # -preset fast: 转码速度与压缩率的平衡 (可选: ultrafast, superfast, veryfast, faster, fast, medium, slow, slower, veryslow, ultralsow)
        # -crf 23: 控制质量 (CRF scale, lower = higher quality/bigger size, 18-28 is typical range)
        # -c:a aac: 使用 AAC 音频编码器 (MP4 容器常用)
        # -strict experimental: (可能需要，取决于 ffmpeg 版本) 启用实验性编码器
        # output.mp4: 输出文件
        cmd = [
            "ffmpeg",
            "-i",
            str(temp_path),  # 输入临时文件
            "-c:v",
            "libx264",  # 视频编码为 H.264
            "-preset",
            "fast",  # 转码预设
            "-crf",
            "23",  # 视频质量
            "-c:a",
            "aac",  # 音频编码为 AAC
            "-y",  # 覆盖输出文件 (如果存在)
            str(final_path),  # 输出最终文件
            "-loglevel",
            "error",  # 只输出错误日志，减少 stdout/stderr 冗余
        ]

        # 异步执行 ffmpeg 命令
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            error_msg = stderr.decode()
            raise RuntimeError(
                f"FFmpeg failed with return code {process.returncode}: {error_msg}"
            )
        return unique_filename

    except Exception as e:
        if final_path.exists():
            final_path.unlink(missing_ok=True)
        raise e
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)


async def save_image_file_to_storage(file: UploadFile) -> str:
    ensure_directory_exists(IMAGE_STORAGE_DIR)
    file_ext = "jpg"
    if file.content_type == "image/png":
        file_ext = "png"
    elif file.content_type == "image/jpeg" or file.content_type == "image/jpg":
        file_ext = "jpg"
    unique_filename = f"image_{uuid.uuid4()}.{file_ext}"
    final_path = IMAGE_STORAGE_DIR / unique_filename
    content = await file.read()
    final_path.write_bytes(content)
    return unique_filename
