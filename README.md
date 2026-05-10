# MoviePilot 自定义插件库

个人 MoviePilot 插件集合，可作为自定义插件源引入 MoviePilot。

## 使用方法

1. 在 MoviePilot 中：`插件管理 → 添加插件源`
2. 填入本仓库 URL：`https://github.com/lilde90/moviepilot-custom-plugins`
3. 在插件列表中安装需要的插件

## 插件列表

### LibraryScraper（媒体库刮削增强版）

基于 jxxghp 的 [libraryscraper](https://github.com/jxxghp/MoviePilot-Plugins) 增强而来。

**原有功能：**
- 定时遍历媒体库目录，补齐缺失的元数据和图片
- 支持按路径强制指定媒体类型（目录路径#电影 / 目录路径#电视剧）
- 支持覆盖模式（force_all）和不覆盖模式
- 优先读取本地 nfo 文件中的 tmdbid

**v3.0.0 新增功能：**

1. **4K UHD 蓝光原盘识别**
   - 自动从目录名识别 UHD / 4K / 2160p 标签
   - 检测目录是否包含 BDMV / CERTIFICATE 物理结构

2. **BDMV/STREAM 刮削跳过**
   - 自动跳过蓝光原盘内部子目录（BDMV、STREAM、PLAYLIST、CLIPINF 等）
   - 蓝光原盘仅刮削根目录，避免对 m2ts 等文件无效刮削

3. **Fanart 访问频率控制**
   - 每个目录刮削之间自动限速
   - 线程安全的速率限制器
   - 可在插件设置中配置请求频率（默认 1.0 次/秒）

4. **Kodi 命名兼容**
   - 刮削完成后自动检查并生成 Kodi 兼容格式的图片文件
   - backdrop → fanart.jpg
   - 剧集缩略图 → {name}-thumb.jpg

## 项目结构

```
moviepilot-custom-plugins/
├── package.v2.json              # v2 插件清单
├── plugins.v2/
│   └── libraryscraper/
│       ├── __init__.py          # 主插件类
│       ├── bluray.py           # 蓝光原盘识别模块
│       ├── fanart.py           # Fanart 频率控制模块
│       └── kodi.py             # Kodi 命名兼容模块
└── README.md
```
