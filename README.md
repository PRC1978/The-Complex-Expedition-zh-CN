# The Complex: Expedition 简体中文

适用于 Windows Steam 版，已验证构建 **23971430**。翻译由 AI 辅助制作，包含界面、140 条剧情中文字幕、176 个场景文字键、58 张标牌贴图，以及电视档案录像的 54 段中文字幕。

## 安装

1. 从 [GitHub Releases](https://github.com/PRC1978/The-Complex-Expedition-zh-CN/releases/latest) 下载发行版 ZIP，完整解压。
2. 退出游戏。安装需要 [Python 3.10 或更新版本](https://www.python.org/downloads/windows/)。如需电视字幕，还需要支持 `libass` 和 `libx264` 的 [FFmpeg](https://ffmpeg.org/download.html)。Windows 可用 `winget install --id Gyan.FFmpeg --exact`，安装后重新打开命令行。
3. 双击 `install.cmd`。安装器会查找 Steam 库，也可手动指定游戏安装目录。首次运行需要联网下载 repak 和 retoc。

安装器从本机 Steam 文件生成补丁，保留原版配音和电视录像的原音轨。原版电视录像会备份到游戏目录内的 `TheComplexExpedition\ZhCNBackup`。

如需跳过电视字幕，可以仅安装界面、剧情字幕和标牌。

```powershell
.\install.cmd --no-tv
```

可以手动指定安装路径。

```powershell
.\install.cmd "D:\SteamLibrary\steamapps\common\The Complex Expedition"
```

退出游戏后可以运行以下命令还原。

```powershell
.\install.cmd --uninstall
```

## 已知情况

部分由引擎动态生成的设置值仍显示英文，例如无边框全屏的 `WindowedFullscreen`。少数录音噪声较重，保留能辨认的台词与声音提示。游戏更新后如提示校验失败，请先核对构建版本。

发行包内只有译文、差分和安装脚本。游戏本体、原版配音和录像请从 Steam 获取。
