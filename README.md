# SPlayer Touch Bar

给 [SPlayer](https://github.com/SPlayer-Dev/SPlayer) 加 Touch Bar 支持的补丁工具。

适用于 **SPlayer 3.1.1**（Electron 41.7.1 + Vue 3）。

> SPlayer 上游仓库已归档（2026-07-17 转只读），后续开发在 [SPlayer-Next](https://github.com/SPlayer-Dev/SPlayer-Next)。

## 效果

```
[⏮] [⏸/▶] [⏭]   3:33 / 5:28   [词]   THANK YOU FOR THE HOPE,
```

| 元素 | 功能 |
|---|---|
| ⏮ / ⏸▶ / ⏭ | 上一首、播放暂停、下一首 |
| 时间 | 播放进度 / 总时长 |
| 词 | 切换桌面歌词窗口 |
| 歌词 | 实时显示当前唱的那一句 |

长歌词按词边界自动分页翻转，翻页速度跟随该句时长自适应。

## 安装

需要 Node.js 20+ / Python 3。

```bash
git clone https://github.com/Ibnvanli/splayer-touchbar.git
cd splayer-touchbar
./install.sh
```

脚本会自动备份原版 asar、解包、注入、重建、安装、重启。

自定义路径：

```bash
./install.sh /Applications/SPlayer.app
```

## 还原

安装时会把原始 asar 备份到临时目录，结束时打印路径。默认：

```bash
cp /tmp/xxx/app.asar.orig "/Applications/Splayer.app/Contents/Resources/app.asar"
killall SPlayer; open -a Splayer
```

## 手动步骤

```bash
# 1. 备份
cp "/Applications/Splayer.app/Contents/Resources/app.asar" ~/app.asar.orig

# 2. 解出主进程
npx asar extract-file ~/app.asar.orig out/main/index.js

# 3. 注入
python3 patch/inject.py index.js index.patched.js

# 4. 重建 asar
python3 patch/rebuild_asar.py ~/app.asar.orig index.patched.js ~/app.asar.new

# 5. 装回去
cp ~/app.asar.new "/Applications/Splayer.app/Contents/Resources/app.asar"

# 6. 重启
killall SPlayer; env -u ELECTRON_RUN_AS_NODE open -a Splayer
```

## 结构

```
.
├── install.sh                 一键安装
├── patch/
│   ├── inject.py              注入 TouchBar（5 处改动）
│   └── rebuild_asar.py        精确替换 asar 内单个文件
└── docs/
    ├── INJECT.md              每处改动的详细说明
    └── NOTES.md               完整技术记录
```

仓库不含 SPlayer 的任何代码，注入脚本处理的是你本机的文件。

## 原理

SPlayer 用的是 Electron，官方提供 `TouchBar` API 但没接入。这个工具在主进程里补上：

```javascript
const { TouchBarButton, TouchBarLabel, TouchBarSpacer } = TouchBar;
win.setTouchBar(new TouchBar({ items: [...] }));
```

按钮通过 SPlayer 已有的 IPC 通道控制播放（`play` / `pause` / `playPrev` / `playNext`），
歌词从 `desktop-lyric:update-data` 拿，进度从 `set-progress` 拿。

## 踩过的坑

完整记录见 [docs/NOTES.md](docs/NOTES.md)。挑几个：

**主进程是 ESM，没有 `require`**

```javascript
require("fs").appendFileSync(...)   // ✗ 抛异常后被 catch 吞掉
import { appendFileSync } from "fs"; // ✓
```

**播放状态值首字母大写**

```javascript
RX("Playing")   // 不是 "playing"
```

**时间是毫秒不是秒**

`set-progress` 传的 `currentTime: 64004` 是毫秒。

**歌词不在 `play-lyric-change` 里**

那个通道只带时间。要主动发 `desktop-lyric:request-data` 让渲染进程回完整数据。

**asar 不能整体重打包**

`better-sqlite3` 等原生模块必须留在 `app.asar.unpacked`，重打包会丢 `unpacked` 标记。
必须精确替换单个文件并调整 header 里 378 个 offset。

**`TouchBarLabel` 会吃掉行尾空格**

想靠补空格固定宽度不行，后面控件还是会跟着漂。解法是把歌词放到 items 最后。

## 兼容性

| 项目 | 说明 |
|---|---|
| SPlayer | 3.1.1 已验证；其他版本需重新定位代码位置 |
| macOS | 需要 Touch Bar 硬件 |
| 签名 | adhoc，改完不用重签 |
| SPlayer-Next | 未测试 |

## 许可

本仓库代码 MIT。

SPlayer 本身是 AGPL-3.0。本工具修改的是其运行产物，不分发原项目代码。
