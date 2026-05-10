import shutil
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from typing import List, Tuple, Dict, Any

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app import schemas
from app.chain.media import MediaChain
from app.core.config import settings
from app.core.metainfo import MetaInfoPath
from app.db.transferhistory_oper import TransferHistoryOper
from app.helper.nfo import NfoReader
from app.log import logger
from app.plugins import _PluginBase
from app.schemas import MediaType
from app.utils.system import SystemUtils

from .bluray import is_bluray_dir, should_skip_file, get_bluray_root
from .fanart import FanartRateLimiter
from .kodi import get_kodi_alternative_path


class LibraryScraper(_PluginBase):
    # 插件名称
    plugin_name = "媒体库刮削(增强版)"
    # 插件描述
    plugin_desc = "定时对媒体库进行刮削，补齐缺失元数据和图片。支持4K原盘识别、BDMV跳过、Fanart频率控制、Kodi命名兼容。"
    # 插件图标
    plugin_icon = "scraper.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "lilde90"
    # 作者主页
    author_url = "https://github.com/lilde90"
    # 插件配置项ID前缀
    plugin_config_prefix = "libraryscraper_"
    # 加载顺序
    plugin_order = 7
    # 可使用的用户级别
    user_level = 1

    # 私有属性
    _scheduler = None
    _scraper = None
    _enabled = False
    _onlyonce = False
    _cron = None
    _mode = ""
    _scraper_paths = ""
    _exclude_paths = ""
    _fanart_rate: float = 1.0
    # 退出事件
    _event = Event()
    # Fanart 限速器
    _rate_limiter: FanartRateLimiter = None

    def init_plugin(self, config: dict = None):
        if config:
            self._enabled = config.get("enabled")
            self._onlyonce = config.get("onlyonce")
            self._cron = config.get("cron")
            self._mode = config.get("mode") or ""
            self._scraper_paths = config.get("scraper_paths") or ""
            self._exclude_paths = config.get("exclude_paths") or ""
            self._fanart_rate = float(config.get("fanart_rate") or 1.0)

        self.stop_service()

        if self._fanart_rate > 0:
            self._rate_limiter = FanartRateLimiter(rate=self._fanart_rate)

        if self._enabled or self._onlyonce:
            if self._onlyonce:
                logger.info(f"媒体库刮削服务，立即运行一次")
                self._scheduler = BackgroundScheduler(timezone=settings.TZ)
                self._scheduler.add_job(func=self.__libraryscraper, trigger='date',
                                        run_date=datetime.now(tz=pytz.timezone(settings.TZ)) + timedelta(seconds=3),
                                        name="媒体库刮削")
                self._onlyonce = False
                self.update_config({
                    "onlyonce": False,
                    "enabled": self._enabled,
                    "cron": self._cron,
                    "mode": self._mode,
                    "scraper_paths": self._scraper_paths,
                    "exclude_paths": self._exclude_paths,
                    "fanart_rate": self._fanart_rate,
                })
                if self._scheduler.get_jobs():
                    self._scheduler.print_jobs()
                    self._scheduler.start()

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        pass

    def get_service(self) -> List[Dict[str, Any]]:
        if self._enabled and self._cron:
            return [{
                "id": "LibraryScraper",
                "name": "媒体库刮削(增强版)",
                "trigger": CronTrigger.from_crontab(self._cron),
                "func": self.__libraryscraper,
                "kwargs": {}
            }]
        elif self._enabled:
            return [{
                "id": "LibraryScraper",
                "name": "媒体库刮削(增强版)",
                "trigger": CronTrigger.from_crontab("0 0 */7 * *"),
                "func": self.__libraryscraper,
                "kwargs": {}
            }]
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        return [
            {
                'component': 'VForm',
                'content': [
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {'cols': 12, 'md': 6},
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'enabled',
                                            'label': '启用插件',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {'cols': 12, 'md': 6},
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'onlyonce',
                                            'label': '立即运行一次',
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {'cols': 12, 'md': 6},
                                'content': [
                                    {
                                        'component': 'VSelect',
                                        'props': {
                                            'model': 'mode',
                                            'label': '覆盖模式',
                                            'items': [
                                                {'title': '不覆盖已有元数据', 'value': ''},
                                                {'title': '覆盖所有元数据和图片', 'value': 'force_all'},
                                            ]
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {'cols': 12, 'md': 6},
                                'content': [
                                    {
                                        'component': 'VCronField',
                                        'props': {
                                            'model': 'cron',
                                            'label': '执行周期',
                                            'placeholder': '5位cron表达式，留空自动'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {'cols': 12, 'md': 6},
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'fanart_rate',
                                            'label': 'Fanart请求频率(次/秒)',
                                            'type': 'number',
                                            'placeholder': '默认1.0，值越小越慢'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {'cols': 12},
                                'content': [
                                    {
                                        'component': 'VTextarea',
                                        'props': {
                                            'model': 'scraper_paths',
                                            'label': '刮削路径',
                                            'rows': 5,
                                            'placeholder': '每一行一个目录'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {'cols': 12},
                                'content': [
                                    {
                                        'component': 'VTextarea',
                                        'props': {
                                            'model': 'exclude_paths',
                                            'label': '排除路径',
                                            'rows': 2,
                                            'placeholder': '每一行一个目录'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {'cols': 12},
                                'content': [
                                    {
                                        'component': 'VAlert',
                                        'props': {
                                            'type': 'info',
                                            'variant': 'tonal',
                                            'text': '刮削路径后拼接#电视剧/电影，强制指定该媒体路径媒体类型。'
                                                    '不加默认根据文件名自动识别媒体类型。'
                                                    '增强版支持：自动识别4K原盘并跳过BDMV/STREAM子目录；'
                                                    'Fanart频率控制；Kodi兼容命名。'
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ], {
            "enabled": False,
            "cron": "",
            "mode": "",
            "fanart_rate": 1.0,
            "scraper_paths": "",
            "exclude_paths": ""
        }

    def get_page(self) -> List[dict]:
        pass

    def __libraryscraper(self):
        """
        开始刮削媒体库
        """
        if not self._scraper_paths:
            return
        exclude_paths = self._exclude_paths.split("\n")
        paths = self._scraper_paths.split("\n")
        scraper_paths = []
        for path in paths:
            if not path:
                continue
            mtype = None
            if str(path).count("#") == 1:
                mtype = next(
                    (mediaType for mediaType in MediaType.__members__.values() if
                     mediaType.value == str(str(path).split("#")[1])),
                    None)
                path = str(path).split("#")[0]
            scraper_path = Path(path)
            if not scraper_path.exists():
                logger.warning(f"媒体库刮削路径不存在：{path}")
                continue
            logger.info(f"开始检索目录：{path} {mtype} ...")
            files = SystemUtils.list_files(scraper_path, settings.RMT_MEDIAEXT)
            for file_path in files:
                if self._event.is_set():
                    logger.info(f"媒体库刮削服务停止")
                    return
                # 跳过排除目录
                exclude_flag = False
                for exclude_path in exclude_paths:
                    try:
                        if file_path.is_relative_to(Path(exclude_path)):
                            exclude_flag = True
                            break
                    except Exception as err:
                        print(str(err))
                if exclude_flag:
                    logger.debug(f"{file_path} 在排除目录中，跳过 ...")
                    continue

                # 识别媒体类型（提前识别，蓝光原盘检测也需要）
                if not mtype:
                    file_meta = MetaInfoPath(file_path)
                    fmtype = file_meta.type
                else:
                    file_meta = None
                    fmtype = mtype

                # 跳过蓝光原盘内部子目录文件 (BDMV/STREAM/PLAYLIST/CLIPINF 等)
                if should_skip_file(file_path, scraper_path):
                    logger.debug(f"{file_path} 位于蓝光原盘内部目录，跳过 ...")
                    # 将蓝光原盘根目录加入刮削列表
                    bluray_root = get_bluray_root(file_path, scraper_path)
                    if bluray_root:
                        btype = fmtype if fmtype and fmtype != MediaType.UNKNOWN else MediaType.MOVIE
                        root_item = (bluray_root, btype)
                        if root_item not in scraper_paths:
                            logger.info(f"发现蓝光原盘目录：{root_item}")
                            scraper_paths.append(root_item)
                    continue

                rename_format = settings.TV_RENAME_FORMAT \
                    if fmtype == MediaType.TV else settings.MOVIE_RENAME_FORMAT
                rename_format_level = len(rename_format.split("/")) - 1
                if rename_format_level < 1:
                    continue
                media_path = file_path.parents[rename_format_level - 1]
                dir_item = (media_path, fmtype)
                if dir_item not in scraper_paths:
                    logger.info(f"发现目录：{dir_item}")
                    scraper_paths.append(dir_item)

        if scraper_paths:
            for item in scraper_paths:
                # Fanart 限速：每个目录之间暂停
                if self._rate_limiter:
                    self._rate_limiter.acquire_sync()
                logger.info(f"开始刮削目录：{item[0]} ...")
                self.__scrape_dir(path=item[0], mtype=item[1])
        else:
            logger.info(f"未发现需要刮削的目录")

    def __scrape_dir(self, path: Path, mtype: MediaType):
        """
        刮削一个目录，该目录必须是媒体文件目录
        """
        # 检测是否为蓝光原盘，记录4K标识
        bluray = is_bluray_dir(path)

        # 优先读取本地nfo文件
        tmdbid = None
        if mtype == MediaType.MOVIE:
            movie_nfo = path / "movie.nfo"
            if movie_nfo.exists():
                tmdbid = self.__get_tmdbid_from_nfo(movie_nfo)
            file_nfo = path / (path.stem + ".nfo")
            if not tmdbid and file_nfo.exists():
                tmdbid = self.__get_tmdbid_from_nfo(file_nfo)
        else:
            tv_nfo = path / "tvshow.nfo"
            if tv_nfo.exists():
                tmdbid = self.__get_tmdbid_from_nfo(tv_nfo)
        if tmdbid:
            logger.info(f"读取到本地nfo文件的tmdbid：{tmdbid}")
            mediainfo = self.chain.recognize_media(tmdbid=tmdbid, mtype=mtype)
        else:
            meta = MetaInfoPath(path)
            meta.type = mtype
            mediainfo = self.chain.recognize_media(meta=meta)
        if not mediainfo:
            logger.warn(f"未识别到媒体信息：{path}")
            return

        # 如果未开启新增已入库媒体是否跟随TMDB信息变化则根据tmdbid查询之前的title
        if not settings.SCRAP_FOLLOW_TMDB:
            transfer_history = TransferHistoryOper().get_by_type_tmdbid(
                tmdbid=mediainfo.tmdb_id, mtype=mediainfo.type.value)
            if transfer_history:
                mediainfo.title = transfer_history.title

        # 获取图片（Fanart 限速在 MoviePilot 核心 FanartModule 中已处理）
        self.chain.obtain_images(mediainfo)

        # 蓝光原盘仅刮削根目录，跳过子文件处理
        fileitem = schemas.FileItem(
            storage="local",
            type="dir",
            path=str(path).replace("\\", "/") + "/",
            name=path.name,
            basename=path.stem,
            modify_time=path.stat().st_mtime,
        )

        # 刮削元数据
        MediaChain().scrape_metadata(
            fileitem=fileitem,
            mediainfo=mediainfo,
            overwrite=True if self._mode else False
        )

        # 蓝光原盘：仅对根目录生成 NFO 和图片，不递归
        if bluray:
            logger.info(f"{path} 检测为蓝光原盘，仅刮削根目录")

        # Kodi 命名兼容：检查并补充 Kodi 格式文件
        self.__ensure_kodi_naming(path)

        logger.info(f"{path} 刮削完成")

    def __ensure_kodi_naming(self, dir_path: Path):
        """
        确保目录中存在 Kodi 兼容命名的图片文件
        """
        if not dir_path.is_dir():
            return
        for img_file in dir_path.iterdir():
            if not img_file.is_file():
                continue
            if img_file.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            kodi_path = get_kodi_alternative_path(img_file)
            if kodi_path and not kodi_path.exists():
                try:
                    shutil.copy2(img_file, kodi_path)
                    logger.debug(f"Kodi兼容命名：{kodi_path}")
                except Exception as err:
                    logger.warn(f"Kodi兼容文件创建失败：{str(err)}")

    @staticmethod
    def __get_tmdbid_from_nfo(file_path: Path):
        """
        从nfo文件中获取tmdbid
        """
        if not file_path:
            return None
        xpaths = [
            "uniqueid[@type='Tmdb']",
            "uniqueid[@type='tmdb']",
            "uniqueid[@type='TMDB']",
            "tmdbid"
        ]
        try:
            reader = NfoReader(file_path)
            for xpath in xpaths:
                tmdbid = reader.get_element_value(xpath)
                if tmdbid:
                    return tmdbid
        except Exception as err:
            logger.warn(f"从nfo文件中获取tmdbid失败：{str(err)}")
        return None

    def stop_service(self):
        """
        退出插件
        """
        try:
            if self._scheduler:
                self._scheduler.remove_all_jobs()
                if self._scheduler.running:
                    self._event.set()
                    self._scheduler.shutdown()
                    self._event.clear()
                self._scheduler = None
        except Exception as e:
            print(str(e))
