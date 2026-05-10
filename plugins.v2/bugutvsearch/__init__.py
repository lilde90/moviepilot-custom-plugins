import re
import time
from datetime import datetime
from threading import Event
from typing import List, Tuple, Dict, Any, Optional

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from bs4 import BeautifulSoup

from app.chain.subscribe import SubscribeChain
from app.core.config import settings
from app.core.context import TorrentInfo
from app.log import logger
from app.plugins import _PluginBase
from app.schemas import MediaType
from app.utils.http import RequestUtils


class BugutvSearch(_PluginBase):
    plugin_name = "布谷TV搜索"
    plugin_desc = "接入bugutv.vip搜索与订阅，支持Cookie认证、分类过滤、磁力链接提取。"
    plugin_version = "1.0.0"
    plugin_icon = "search.png"
    plugin_author = "lilde90"
    author_url = "https://github.com/lilde90"
    plugin_order = 12
    user_level = 1

    _enabled = False
    _cookie = ""
    _base_url = "https://www.bugutv.vip"
    _cat_movie = ""
    _cat_tv = ""
    _monitor_cron = "0 * * * *"
    _auto_subscribe = False
    _rate_limit = 10
    _scheduler = None
    _event = Event()

    def init_plugin(self, config: dict = None):
        try:
            from bs4 import BeautifulSoup as _bs4_check
        except ImportError:
            logger.error("BugutvSearch 缺少依赖: pip install beautifulsoup4 lxml")
            return

        if config:
            self._enabled = config.get("enabled", False)
            self._cookie = config.get("cookie", "")
            self._base_url = config.get("base_url", "https://www.bugutv.vip").rstrip("/")
            self._cat_movie = config.get("cat_movie", "")
            self._cat_tv = config.get("cat_tv", "")
            self._monitor_cron = config.get("monitor_cron", "0 * * * *")
            self._auto_subscribe = config.get("auto_subscribe", False)
            self._rate_limit = int(config.get("rate_limit", 10)) or 10

        self.stop_service()

        if self._enabled and self._auto_subscribe and self._monitor_cron:
            self._scheduler = BackgroundScheduler(timezone=settings.TZ)
            self._scheduler.add_job(
                func=self._monitor_new_posts,
                trigger=CronTrigger.from_crontab(self._monitor_cron),
                name="BugutvSearch监控"
            )
            self._scheduler.start()
            logger.info(f"布谷TV监控已启动，周期: {self._monitor_cron}")

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/test_cookie",
                "endpoint": self._api_test_cookie,
                "methods": ["POST"],
                "auth": "apikey",
                "summary": "测试Cookie有效性",
                "description": "使用已配置的Cookie尝试访问bugutv首页，验证是否登录有效",
            },
            {
                "path": "/search",
                "endpoint": self._api_search,
                "methods": ["GET"],
                "auth": "apikey",
                "summary": "手动搜索测试",
                "description": "根据关键词搜索bugutv并返回结果",
            },
        ]

    def get_service(self) -> List[Dict[str, Any]]:
        if self._enabled and self._auto_subscribe and self._monitor_cron:
            return [{
                "id": "BugutvSearchMonitor",
                "name": "布谷TV新内容监控",
                "trigger": CronTrigger.from_crontab(self._monitor_cron),
                "func": self._monitor_new_posts,
                "kwargs": {},
            }]
        return []

    def get_module(self) -> Dict[str, Any]:
        return {
            "search_torrents": self.search_torrents,
            "async_search_torrents": self.async_search_torrents,
            "refresh_torrents": self.refresh_torrents,
        }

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
                                            'model': 'auto_subscribe',
                                            'label': '发现新内容自动添加订阅',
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
                                            'model': 'cookie',
                                            'label': '登录Cookie',
                                            'rows': 4,
                                            'placeholder': '将登录bugutv.vip后的完整Cookie粘贴到此处',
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
                                            'model': 'base_url',
                                            'label': '站点地址',
                                            'placeholder': 'https://www.bugutv.vip',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {'cols': 12, 'md': 6},
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'rate_limit',
                                            'label': '请求间隔(秒)',
                                            'type': 'number',
                                            'placeholder': '10',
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
                                            'model': 'cat_movie',
                                            'label': '电影分类ID',
                                            'placeholder': '留空不过滤，例如: 4',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {'cols': 12, 'md': 6},
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'cat_tv',
                                            'label': '电视剧分类ID',
                                            'placeholder': '留空不过滤，例如: 5',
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
                                        'component': 'VCronField',
                                        'props': {
                                            'model': 'monitor_cron',
                                            'label': '新内容监控周期',
                                            'placeholder': '0 * * * *',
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
                                            'text': '使用前请先在MoviePilot站点管理中手动添加bugutv.vip站点。'
                                                    '搜索时插件会自动拦截bugutv域名的搜索请求，使用配置的Cookie抓取结果。'
                                                    '监控功能需要同时开启"自动添加订阅"和配置监控周期。'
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
            "cookie": "",
            "base_url": "https://www.bugutv.vip",
            "cat_movie": "",
            "cat_tv": "",
            "monitor_cron": "0 * * * *",
            "auto_subscribe": False,
            "rate_limit": 10,
        }

    def get_page(self) -> List[dict]:
        return []

    def stop_service(self):
        try:
            if self._scheduler:
                self._scheduler.remove_all_jobs()
                if self._scheduler.running:
                    self._event.set()
                    self._scheduler.shutdown()
                    self._event.clear()
                self._scheduler = None
        except Exception as e:
            logger.error(f"停止布谷TV服务出错: {e}")

    # ===== Module: search_torrents =====

    def search_torrents(self, site: dict, keyword: str = None,
                        mtype: MediaType = None, cat: str = None,
                        page: int = 0) -> List[TorrentInfo]:
        return self._do_search(site, keyword, mtype, cat, page)

    async def async_search_torrents(self, site: dict, keyword: str = None,
                                    mtype: MediaType = None, cat: str = None,
                                    page: int = 0) -> List[TorrentInfo]:
        return self._do_search(site, keyword, mtype, cat, page)

    def refresh_torrents(self, site: dict, keyword: str = None,
                         cat: str = None, page: int = 0) -> List[TorrentInfo]:
        return self._do_search(site, keyword, None, cat, page)

    def _is_bugutv_site(self, site: dict) -> bool:
        domain = (site.get("domain") or "").lower()
        return "bugutv.vip" in domain or "bugutv" in domain

    # ===== API endpoints =====

    async def _api_test_cookie(self):
        """测试Cookie是否有效"""
        req = RequestUtils(
            cookies=self._cookie,
            ua=settings.USER_AGENT,
            timeout=15,
            content_type="text/html",
            accept_type="text/html",
        )
        try:
            res = req.get(self._base_url)
            if not res or res.status_code != 200:
                return {"status": "error", "message": f"请求失败: HTTP {res.status_code if res else 'no response'}"}
            html = res.text
            if "wp-login.php" in html or ("登录" in html and "password" in html.lower()):
                return {"status": "error", "message": "Cookie已过期或无效，返回了登录页面"}
            return {"status": "ok", "message": "Cookie有效", "url": self._base_url}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    async def _api_search(self, keyword: str, cat: str = ""):
        """手动搜索测试"""
        items = self._fetch_search_results(keyword, cat)
        return {"status": "ok", "keyword": keyword, "count": len(items), "results": items}

    # ===== Monitor =====

    def _monitor_new_posts(self):
        """定时监控bugutv首页新内容，自动创建订阅"""
        if not self._enabled or not self._auto_subscribe:
            return

        logger.info("布谷TV开始监控新内容...")
        items = self._fetch_search_results("", "")
        if not items:
            return

        seen_key = "seen_posts"
        seen_posts = set(self.get_data(seen_key) or [])

        new_posts = []
        for item in items:
            if item["url"] not in seen_posts:
                new_posts.append(item)

        if not new_posts:
            logger.info(f"布谷TV监控: 无新内容 ({len(items)} 条已存在)")
            return

        logger.info(f"布谷TV监控: 发现 {len(new_posts)} 条新内容")

        for post in new_posts:
            mtype = self._detect_media_type(post["title"])
            logger.info(f"布谷TV新内容: [{mtype.value if mtype else '?'}] {post['title']}")
            try:
                SubscribeChain().add(
                    title=post["title"],
                    year=datetime.now().strftime("%Y"),
                    mtype=mtype,
                    source="bugutv",
                    message=False,
                )
            except Exception as e:
                logger.warning(f"添加订阅失败 [{post['title']}]: {e}")

        seen_posts.update(item["url"] for item in new_posts)
        # 保留最近200条
        if len(seen_posts) > 200:
            seen_posts = set(list(seen_posts)[-200:])
        self.save_data(seen_key, list(seen_posts))

    # ===== Core =====

    def _do_search(self, site: dict, keyword: str, mtype: Optional[MediaType],
                   cat: Optional[str], page: int = 0) -> List[TorrentInfo]:
        """执行搜索：列表页 → 逐个详情页 → 提取磁力 → 组装TorrentInfo"""
        if not self._enabled or not keyword:
            return []

        if not self._is_bugutv_site(site):
            return []

        search_cat = cat or ""
        if not search_cat and mtype:
            if mtype == MediaType.MOVIE:
                search_cat = self._cat_movie
            elif mtype == MediaType.TV:
                search_cat = self._cat_tv

        items = self._fetch_search_results(keyword, search_cat)
        if not items:
            return []

        results = []
        for i, item in enumerate(items):
            if self._event.is_set():
                break

            if i > 0:
                time.sleep(self._rate_limit)

            magnet = self._fetch_detail_magnet(item["url"])

            torrent = TorrentInfo(
                site=site.get("id"),
                site_name=site.get("name", "布谷TV"),
                site_cookie=self._cookie,
                site_ua=settings.USER_AGENT,
                site_proxy=site.get("proxy", False),
                site_order=site.get("pri", 0),
                title=item["title"],
                description=item["title"],
                enclosure=magnet or "",
                page_url=item["url"],
                size=0,
                seeders=0,
                peers=0,
            )
            results.append(torrent)

        logger.info(f"bugutv 搜索完成: {keyword} → {len(results)} 条结果 "
                    f"({sum(1 for r in results if r.enclosure)} 条含磁力)")
        return results

    def _fetch_search_results(self, keyword: str, cat: str) -> list:
        """搜索列表页，返回 [{"title": str, "url": str}, ...]"""
        url = f"{self._base_url}/"
        params = {"s": keyword}
        if cat:
            params["cat"] = cat

        req = RequestUtils(
            cookies=self._cookie,
            ua=settings.USER_AGENT,
            timeout=30,
            content_type="text/html",
            accept_type="text/html",
        )
        try:
            res = req.get(url, params=params)
            if not res or res.status_code != 200:
                logger.error(f"bugutv 搜索请求失败: {res.status_code if res else 'no response'}")
                return []
            html = res.text
        except Exception as e:
            logger.error(f"bugutv 搜索请求异常: {e}")
            return []

        if "wp-login.php" in html or "登录" in html:
            logger.warning("bugutv Cookie可能已过期，返回了登录页面")
            return []

        soup = BeautifulSoup(html, "lxml")
        results = []

        for article in soup.select("article"):
            link = article.select_one("h2.entry-title a, a[rel='bookmark'], .post-title a, h2 a")
            if link and link.get("href"):
                title = link.get_text(strip=True)
                href = link.get("href")
                if title and href:
                    results.append({"title": title, "url": href})

        if not results:
            for a_tag in soup.select("a[href]"):
                href = a_tag.get("href", "")
                text = a_tag.get_text(strip=True)
                if text and href and href != self._base_url and "page" not in href:
                    results.append({"title": text, "url": href})

        logger.info(f"bugutv 搜索 '{keyword}' 获取 {len(results)} 条结果")
        return results

    def _fetch_detail_magnet(self, detail_url: str) -> Optional[str]:
        """从详情页提取磁力链接"""
        req = RequestUtils(
            cookies=self._cookie,
            ua=settings.USER_AGENT,
            timeout=30,
            content_type="text/html",
            accept_type="text/html",
        )
        try:
            res = req.get(detail_url)
            if not res or res.status_code != 200:
                logger.warning(f"bugutv 详情页请求失败: {detail_url}")
                return None
            html = res.text
        except Exception as e:
            logger.error(f"bugutv 详情页请求异常: {e}")
            return None

        # 正则匹配磁力链接
        magnet_pattern = r'magnet:\?xt=urn:[a-z0-9]+:[a-zA-Z0-9]{32,}'
        match = re.search(magnet_pattern, html)
        if match:
            return match.group(0)

        # 也尝试找磁力链接的 href
        soup = BeautifulSoup(html, "lxml")
        for a_tag in soup.select("a[href]"):
            href = a_tag.get("href", "")
            if href.startswith("magnet:"):
                return href

        return None

    def _detect_media_type(self, title: str) -> Optional[MediaType]:
        """根据标题关键词推断媒体类型"""
        tv_patterns = [
            r'第\s*\d+\s*季', r'S\d{2}', r'S\d{1}\b', r'EP?\d+',
            r'第\s*\d+\s*集', r'季', r'集',
        ]
        for pattern in tv_patterns:
            if re.search(pattern, title, re.IGNORECASE):
                return MediaType.TV
        return MediaType.MOVIE
