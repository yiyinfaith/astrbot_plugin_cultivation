# 第三方开源致谢与许可声明（Third-Party Notices）

本项目在设计与实现过程中参考并派生自以下开源项目，特此致谢：

## 1. astrbot_plugin_monixiuxian2
- **原作者**：xiaojuwa
- **项目地址**：https://github.com/xiaojuwa/astrbot_plugin_monixiuxian2
- **许可证**：GNU Affero General Public License v3.0 (AGPL-3.0)
- **使用说明**：本项目复用了其基础修仙世界观与静态数值设定（境界表、兵器库、丹药库、储物戒表与基础道具定义），并在此基础上对架构、数据库事务模型、统一历练系统、独立随身灵田（QQ农场偷菜）、全指令前缀化及 AstrBot v4.30 内嵌 WebUI 管理面板进行了深度精简与重写。本项目继续沿用 **AGPL-3.0** 协议开源。

## 2. astrbot_plugin_farm（玩法与可视化灵感参考）
- **作者**：Shu-Ying
- **项目地址**：https://github.com/Shu-Ying/astrbot_plugin_farm
- **许可证**：GNU General Public License v3.0 (GPL-3.0)
- **使用说明**：本项目随身灵田的 2.5D 等距土地可视化交互思路，以及离线虫害推演、除虫、收获枯萎铲除、土地升级瞬熟和作物加锁防误卖机制借鉴了其玩法设计；**未复用其任何源代码或第三方贴图素材**，所有渲染逻辑与国风药园底图均在本项目独立原创实现。

## 3. AstrBot 插件面板与帮助图参考
- **参考**：AstrBot v4.30 插件内嵌视图 (`views/` + `AstrBotPluginView` bridge) 与 `astrbot_plugin_fishing` 面板样式及帮助图卡片布局。
- **字体资源**：`draw/resource/DouyinSansBold.otf`（抖音美好体，SIL OFL 1.1 / 免费商用开源字体），用于渲染 `修仙帮助` 指令总览图片。
