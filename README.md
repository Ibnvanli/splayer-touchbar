# SPlayer Touch Bar

给 [SPlayer](https://github.com/SPlayer-Dev/SPlayer) 加 Touch Bar 支持的补丁。

适用于 **SPlayer 3.1.1**（Electron 41.7.1 + Vue 3）。

## 效果

Touch Bar 上显示一条完整的播放控制栏：

```
[⏮] [⏸/▶] [⏭]    当前歌词一行    0:36 / 2:55    [词]
```

| 元素 | 功能 |
|---|---|
| ⏮ / ⏸▶ / ⏭ | 上一首、播放暂停、下一首 |
| 中间文字 | 实时显示当前正在唱的那句歌词 |
| 时间 | 播放进度 / 总时长 |
| 词 | 切换桌面歌词窗口 |

播放/暂停图标会跟随状态切换。歌词随进度滚动。

## 为什么需要这个

SPlayer 本身没有 Touch Bar 支持。而 M1/M2 时代的 13 寸 MacBook Pro 有这条硬件，放着不用可惜。

Electron 官方提供了 `TouchBar` API，但 SPlayer 没有接入。这个补丁就是把它接上。

## 安装

### 前置

- macOS（有 Touch Bar 的机型）
- SPlayer 3.1.1 已安装
- Node.js 20+

### 步骤

```bash
# 1. 备份原版 asar
cp "/Applications/Splayer.app/Contents/Resources/app.asar" ~/app.asar.backup

# 2. 解出主进程代码
npx asar extract-file "/Applications/Splayer.app/Contents/Resources/app.asar" out/main/index.js

# 3. 应用补丁（手工注入，见 patch/INJECT.md）
#    或者直接用现成的：patch/splayer_main_patched.js

# 4. 重建 asar
python3 patch/rebuild2.py

# 5. 装回去
cp app.asar.v2 "/Applications/Splayer.app/Contents/Resources/app.asar"

# 6. 重启 SPlayer
killall SPlayer; open -a Splayer
```

### 验证

播一首歌，看 Touch Bar。应该出现五个元素。

## 还原

```bash
cp ~/app.asar.backup "/Applications/Splayer.app/Contents/Resources/app.asar"
killall SPlayer; open -a Splayer
```

## 技术细节

完整踩坑记录见 [docs/NOTES.md](docs/NOTES.md)。

几个关键点：

**主进程是 ESM**

```javascript
// ✗ 会静默失败
require("fs").appendFileSync(...)

// ✓ 正确
import { appendFileSync } from "fs";
```

**播放状态值首字母大写**

```javascript
RX("Playing")   // 不是 "playing"
```

**时间单位是毫秒**

`set-progress` 传的 `currentTime: 64004` 是毫秒，不是秒。

**歌词需要主动请求**

`play-lyric-change` 通道不带歌词数组。要发 `desktop-lyric:request-data` 让渲染进程回一份完整的。

**asar 不能整体重打包**

`better-sqlite3` 等原生模块必须留在 `app.asar.unpacked`。必须精确替换单个文件并调整 header offset。

## 兼容性

| 项目 | 说明 |
|---|---|
| SPlayer 版本 | 3.1.1（其他版本需重新定位代码位置） |
| macOS | 需要 Touch Bar 硬件 |
| 签名 | adhoc，改完不用重签 |
| DevNext 版本 | 未测试 |

SPlayer 上游已停止大版本更新，这个补丁可以长期使用。

## 结构

```
.
├── README.md
├── docs/
│   ├── NOTES.md              完整技术记录
│   └── INJECT.md             手工注入步骤
└── patch/
    ├── splayer_main_patched.js   已打好补丁的主进程（2.1MB）
    └── rebuild2.py               asar 精确替换脚本
```

## 许可

补丁代码 MIT。

SPlayer 本身是 AGPL-3.0，这个补丁是对其运行产物的修改，不包含原项目源码。
