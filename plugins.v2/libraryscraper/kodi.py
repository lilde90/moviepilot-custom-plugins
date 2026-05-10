from pathlib import Path
from typing import Optional


def get_kodi_alternative_path(image_path: Path) -> Optional[Path]:
    """
    返回 Kodi 兼容的替代文件路径，无需替代时返回 None

    Kodi 对以下图片有特定命名要求：
    - 背景图: fanart.jpg (替代 backdrop.jpg)
    - 剧集缩略图: {name}-thumb.jpg
    """
    stem = image_path.stem.lower()
    suffix = image_path.suffix

    # backdrop/background/fanart → fanart.jpg (Kodi 背景图命名)
    if any(kw in stem for kw in ("backdrop", "background", "fanart")):
        kodi_path = image_path.parent / f"fanart{suffix}"
        if kodi_path != image_path:
            return kodi_path

    # poster 不需要 Kodi 替代名
    if "poster" in stem:
        return None

    # banner 不需要 Kodi 替代名
    if "banner" in stem:
        return None

    # logo/clearlogo 不需要 Kodi 替代名
    if "logo" in stem or "clearlogo" in stem:
        return None

    # thumb/episode thumb → {name}-thumb.jpg
    # 已经是 thumb.jpg 或以 -thumb 结尾的文件不再追加后缀
    if "thumb" in stem and not stem.startswith("season") and stem != "thumb" and not stem.endswith("-thumb"):
        kodi_path = image_path.parent / f"{image_path.stem}-thumb{suffix}"
        if kodi_path != image_path:
            return kodi_path

    return None
