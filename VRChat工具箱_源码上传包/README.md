# VRChat 工具箱 · Avatar Forge

![封面](docs/cover.png)


自己攒的一个 Windows 桌面小工具，管 VRChat 改模的工程和素材，顺带做点日常辅助。

界面用 WebView2 渲染，后端纯 Python，单文件 exe 直接跑，不用装环境。

## 下载

到 [Releases](../../releases) 页面下载：

- **VRChat工具箱_安装包_x.x.x.exe**：安装版，会创建快捷方式，可从「应用和功能」卸载
- **VRChat工具箱_绿色版_x.x.x.exe**：绿色版，双击直接用

> 没有数字签名，Windows 会提示「未知发布者」，点「更多信息 → 仍要运行」。

## 功能

### 首页导航
打开先看到方块导航，点一下进对应模块。侧栏也能切。

### 项目
- 扫 Unity 工程，显示大小、最近改动、Unity 版本、材质数
- 双击 / 点「启动 Unity」用正确参数打开工程（中文路径不会出问题）
- 实时显示 17999–18004 哪个桥接端口在监听

### 上传前自检
选中工程后检查：Unity 版本、目录是否完整、Library 是否存在、材质/FBX/贴图数量、有没有超过 200 MB 的大文件。

### 素材库
扫描 `.unitypackage`：

- 缩略图（优先用同目录的封面图）
- 从包里读贴图 / 材质 / Prefab / 模型数量，不用打开 Unity
- 自动分类（素体 / 服装 / 妆容 / 道具 / 着色球），可手动改
- 收藏、套装、备注、BOOTH 链接提取
- 拼音搜索（`hm` 能搜到「黑猫」）
- 导出 CSV、包内文件清单、导入到工程

### VRChat 小工具
- OSC 往聊天框发消息（需 VRChat 里开启 OSC）
- 状态轮播：`{时间}` `{CPU使用率}` `{GPU温度}` `{心率}` 等变量
- 翻译（走到免费接口，每天约 5000 字符）
- 收藏模型 / 世界，支持从 Axis 和 VRCX 导入
- 定时关机

### B站视频解析
贴链接、`b23.tv` 短链、BV 号、av 号、直播间都行，出标题、UP 主、封面、时长、分P，可一键复制标题和链接。

### 设备
- 蓝牙心率（标准 HRS 服务，手表要先开心率广播）
- 手机心率推送：本机开 8765 端口，手机 `POST /hr {"bpm":75}` 即可
- SteamVR 追踪器状态（需 SteamVR 运行）
- 灯塔信息（只读）

### 其他
- 日夜主题、无效果 / 毛玻璃 / 液态玻璃三档显示
- 性能悬浮窗（GPU / 显存 / CPU / 内存）
- 启动动画可自定义，支持 10 秒内的视频

## 数据目录

运行后在 exe 同目录生成：

| 路径 | 用途 |
|---|---|
| `data\library.json` | 素材库缓存 |
| `data\meta.json` | 分类、收藏、备注 |
| `data\ui_state.json` | 主题、效果、Unity 路径等设置 |
| `web\thumbs\` | 缩略图缓存 |

升级时直接覆盖 exe，**别删 data**。

## 从源码运行

```bash
pip install pywebview pillow pypinyin bleak openvr
python main.py
```

要求 Windows 10/11 + WebView2 运行时（Win11 自带）。

## 打包

```bash
# 主程序
pyinstaller --onefile --noconsole --name AvatarForge ^
  --icon assets/icon.ico --add-data "web;web" ^
  --hidden-import overlay --hidden-import osc --hidden-import vrcdev ^
  --hidden-import bleak --hidden-import openvr main.py

# 安装包（把主程序塞进 payload）
pyinstaller --onefile --noconsole --name VRChatToolbox_Setup ^
  --icon assets/icon.ico --add-binary "dist/AvatarForge.exe;payload" installer.py
```

## 已知限制

- 没有真实 FPS（要读渲染管线，没做）
- 翻译走免费接口，量大要自己换服务
- 灯塔只能看不能开关（需要厂商私有协议和配对密钥）
- 抖音 / 快手解析没做（风控太严）
- 包内预览图通常只有 128×128，没封面图的素材会有点糊

## 许可

MIT
