from pathlib import Path
from typing import List, Optional

import regex as re

# BDMV 原盘子目录，这些目录内的文件不应被单独刮削
_BLURAY_SUBDIRS = {"BDMV", "CERTIFICATE", "STREAM", "PLAYLIST", "CLIPINF", "AUXDATA", "META", "BACKUP"}

# 4K / UHD 识别关键词
_4K_UHD_PATTERNS = [
    r"2160[Pp]",
    r"4[Kk]",
    r"UHD",
    r"Ultra\s*HD",
    r"UltraHD",
]


def is_bluray_dir(path: Path) -> bool:
    """
    检查目录是否为蓝光原盘（包含 BDMV 或 CERTIFICATE 子目录）
    """
    if not path.is_dir():
        return False
    return (path / "BDMV").is_dir() or (path / "CERTIFICATE").is_dir()


def is_4k_uhd(name: str) -> bool:
    """
    从目录名称或文件名称中识别是否为 4K UHD 资源
    """
    if not name:
        return False
    for pattern in _4K_UHD_PATTERNS:
        if re.search(pattern, name, re.IGNORECASE):
            return True
    return False


def should_skip_file(file_path: Path, root_path: Path) -> bool:
    """
    检查文件是否应该跳过刮削（位于 BDMV/STREAM 等蓝光内部子目录）

    通过对比文件路径和根路径之间的目录部分来判断：
    如果路径中包含 BDMV/STREAM/PLAYLIST 等子目录名，则跳过
    """
    try:
        # 获取相对于 root_path 的路径部分
        rel_parts = file_path.relative_to(root_path).parts
    except ValueError:
        return False

    # 检查路径中是否经过蓝光内部子目录（排除文件名本身）
    for part in rel_parts[:-1]:
        if part.upper() in _BLURAY_SUBDIRS:
            return True
    return False


def get_bluray_root(file_path: Path, root_path: Path) -> Optional[Path]:
    """
    向上遍历目录树，找到包含 BDMV/CERTIFICATE 的蓝光根目录
    如果文件不在蓝光原盘内，返回 None
    """
    current = file_path.parent if file_path.is_file() else file_path
    while len(current.parts) >= len(root_path.parts):
        if is_bluray_dir(current):
            return current
        current = current.parent
    return None


def filter_media_files(files: List[Path], root_path: Path) -> List[Path]:
    """
    过滤媒体文件列表，排除蓝光原盘内部子目录中的文件
    每个蓝光原盘目录只在结果中出现一次（以根目录形式）
    """
    result = []
    seen_bluray_roots = set()

    for file_path in files:
        if should_skip_file(file_path, root_path):
            continue
        bluray_root = get_bluray_root(file_path, root_path)
        if bluray_root:
            if bluray_root in seen_bluray_roots:
                continue
            seen_bluray_roots.add(bluray_root)
        result.append(file_path)

    return result
