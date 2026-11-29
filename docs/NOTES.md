# SPlayer Touch Bar 技术记录

2026-11-28

## 一、目标

给 SPlayer 3.1.1 的 Touch Bar 加上播放控制和歌词显示。

## 二、环境

```
SPlayer      3.1.1
Electron     41.7.1 (Chrome 146.0.7680.216)
架构         arm64
机型         MacBookPro17,1 (M1 13" 2020)
签名         adhoc (TeamIdentifier: not set)
asar         74MB，12368 个文件
主进程       out/main/index.js (2.1MB, esbuild 打包，未混淆)
```

## 三、代码定位

### 主窗口创建

`MainWindow` 类在 `index.js` 第 4213 行附近：

```javascript
create() {
  const store = useStore();
  const { width, height, useBorderless = true } = store.get("window");
  this.win = createWindow({ ... });
  if (!this.win) return null;
  this.win.loadURL(this.winURL);   // ← 在这之前插入 setTouchBar
  ...
}
```

### 可用的 IPC 通道

从渲染进程代码里挖出来的：

**渲染进程监听（主进程可以发）**

```
play                    播放
pause                   暂停
playPrev                上一首
playNext                下一首
desktop-lyric:toggle    切换桌面歌词
desktop-lyric:request-data   请求完整数据
```

**渲染进程发送（主进程接收）**

```
set-progress            { currentTime, duration }   ← 毫秒
media-update-play-state { status: "Playing"|"Paused" }
play-lyric-change       { currentTime, songId, songOffset }
desktop-lyric:update-data  { playStatus, playName, currentTime, lrcData, yrcData, ... }
```

## 四、踩过的坑

### 坑 1：ESM 环境下没有 require

主进程是 `package.json` 里 `"type": "module"`，所以：

```javascript
// ✗ ReferenceError: require is not defined
require("fs").appendFileSync("/tmp/x.log", "...")

// ✓
import { appendFileSync } from "fs";
appendFileSync("/tmp/x.log", "...");
```

**这个坑浪费最久。** 因为日志写不出来，看起来像「代码没执行」，实际是 `require` 抛异常被 catch 吞掉了。

排查过程：
1. 以为 `create()` 没被调用 → 加日志，日志也没有
2. 以为 asar 没装对 → 从 asar 里提取验证，补丁在
3. 以为进程没重启 → 查进程启动时间 vs asar 修改时间，对得上
4. 最后发现：日志语句本身就没执行成功

### 坑 2：播放状态值首字母大写

```javascript
// 渲染进程里的实际代码
RX("Playing")    // 播放
RX("Paused")     // 暂停

// ✗ 我一开始写的
payload.status === "playing"   // 永远 false
```

结果：图标永远显示 ▶，点播放能播，但不会变 ⏸。

### 坑 3：时间是毫秒

```javascript
// 实际收到
set-progress { currentTime: 64004, duration: 160253 }

// ✗ 直接当秒用
fmt(64004)  →  "2328:18"

// ✓ 判断后转换
if (c > 5000) c = c / 1000;
```

### 坑 4：歌词不在 IPC 通道里

`play-lyric-change` 只传：

```javascript
{ currentTime, songId, songOffset }
```

**没有歌词数组。** 我一开始以为 `lyricData.lrcData` 有值，结果一直是 `null`。

歌词实际存在渲染进程的 pinia store (`songLyric`) 里。要拿到得：

```javascript
webContents.send("desktop-lyric:request-data");
```

渲染进程收到这个会回一条完整的：

```javascript
{
  playStatus, playName, artistName, currentTime, songId,
  lrcData: [...],     // ← 这才有
  yrcData: [...],     // ← 逐字歌词
  lyricIndex, lyricLoading
}
```

所以要在主进程里定时请求（我用了 5 秒一次）。

### 坑 5：asar 不能整体重打包

用 `npx asar pack` 重新打包后，SPlayer 起不来。

原因：原版 asar 有 168 个文件标记为 `unpacked`（在 `app.asar.unpacked` 里），重新打包后这些标记丢了，全部塞回 asar 里。

`better-sqlite3` 这类原生模块（`.node` 文件）**必须**在外层才能被 dlopen 加载。

正确做法：精确替换单个文件，保留所有结构。

### 坑 6：ELECTRON_RUN_AS_NODE 环境变量

调试时 SPlayer 一直静默退出（exit code 0，无输出）。

lldb 追踪发现它进了 Node REPL：

```
Welcome to Node.js v24.15.0.
>
```

原因是 shell 里有 `ELECTRON_RUN_AS_NODE=1`。这个变量让 Electron 变成纯 Node。

```bash
env -u ELECTRON_RUN_AS_NODE open -a Splayer
```

## 五、asar 精确替换算法

```python
import struct, json

data = open("app.asar", "rb").read()

# header 结构（4 个 uint32 LE）
# [0] = 4           header size 字段本身的大小
# [1] = header size
# [2] = header string size
# [3] = json size
f1, hdr_size, hdr_str, json_size = struct.unpack("<IIII", data[:16])

# 验证对齐
aligned = (json_size + 3) & ~3
assert hdr_size == 8 + aligned
assert hdr_str == 4 + aligned

data_start = 16 + aligned
header = json.loads(data[16:16+json_size])

# 定位目标文件
node = header
for p in ["out", "main", "index.js"]:
    node = node["files"][p]

old_off = int(node["offset"])
old_sz  = int(node["size"])
new_content = open("index.js", "rb").read()
delta = len(new_content) - old_sz

# 更新节点
node["size"] = len(new_content)
if "integrity" in node:
    del node["integrity"]   # 内容变了，旧哈希无效

# 调整后续所有文件的 offset
def bump(n):
    for name, ch in n.get("files", {}).items():
        if "offset" in ch and int(ch["offset"]) > old_off:
            ch["offset"] = str(int(ch["offset"]) + delta)
        if "files" in ch:
            bump(ch)
bump(header)

# 重建
new_json = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode()
pad = (4 - len(new_json) % 4) % 4
new_json += b"\x00" * pad
new_aligned = len(new_json)

out = struct.pack("<IIII", 4, 8 + new_aligned, 4 + new_aligned, len(new_json))
out += new_json
out += data[data_start:data_start+old_off]
out += new_content
out += data[data_start+old_off+old_sz:]
```

关键点：
- header 必须 4 字节对齐
- 所有 offset > 目标文件 offset 的节点都要 +delta
- 删掉目标文件的 `integrity` 字段（内容变了）

## 六、最终实现

见 `patch/splayer_main_patched.js`，搜索 `TouchBar 注入` 可定位到插入点。

核心逻辑：

```javascript
const { TouchBarButton, TouchBarLabel, TouchBarSpacer } = TouchBar;

const lyricLabel = new TouchBarLabel({ label: "♪" });
const timeLabel  = new TouchBarLabel({ label: "0:00" });
const prevBtn = new TouchBarButton({ label: "⏮", click: () => wc.send("playPrev") });
const playBtn = new TouchBarButton({ label: "▶", click: () => wc.send(playing ? "pause" : "play") });
const nextBtn = new TouchBarButton({ label: "⏭", click: () => wc.send("playNext") });

win.setTouchBar(new TouchBar({ items: [
  prevBtn, playBtn, nextBtn,
  new TouchBarSpacer({ size: "small" }),
  lyricLabel,
  new TouchBarSpacer({ size: "flexible" }),
  timeLabel,
  new TouchBarSpacer({ size: "small" }),
  lyricBtn,
]}));
```

歌词滚动：拿 `currentTime` 和歌词数组，二分找当前行。

```javascript
const pickLine = () => {
  const t = tbState.cur;
  let f = -1;
  for (let i = 0; i < L.length; i++) {
    const st = (L[i].startTime || 0) / 1000;
    if (st <= t + 0.3) f = i; else break;
  }
  if (f !== tbState.idx) {
    tbState.idx = f;
    const txt = L[f].words?.map(w => w.word).join("") || L[f].text || "";
    lyricLabel.label = txt.slice(0, 40);
  }
};
```

## 七、验证

```
Touch Bar 显示：
[⏮] [⏸] [⏭]  To say you got something, and it's all m  0:36 / 2:55  [词]

屏幕歌词：
To say you got something, and it's all m...
```

时间对得上，歌词跟着走，按钮全部响应。

## 八、局限

- 只测了 SPlayer 3.1.1
- 歌词请求间隔 5 秒，切歌时最多延迟 5 秒才更新
- 长歌词截断到 40 字符（Touch Bar 宽度限制）

## 九、最终布局演进

初版布局是「按钮 | 歌词 | 时间 | 词」，用了 `TouchBarSpacer({size:"flexible"})`。

问题：**歌词一变长，右边的时间和按钮就被推着走**。

对比两帧：

```
歌词 38 字符 → 时间在 x≈700
歌词  7 字符 → 时间在 x≈480
```

差 220px，正好是 31 个字符的宽度。

### 试过但无效：补空格固定宽度

```javascript
const padTo = (s) => s + " ".repeat(Math.max(0, 40 - s.length));
```

`TouchBarLabel` 会**吃掉行尾空格**，宽度仍然按实际文字算，控件照样漂移。

### 有效方案：歌词放最后

```
[⏮] [⏸] [⏭]   3:33 / 5:28   [词]   歌词...
 └─────────── 位置固定 ───────────┘   └─ 往右伸 ─┘
```

`items` 从左往右排，最后一项宽度变化不影响前面任何元素。

代价：歌词区变窄。可用视觉宽度约 26 格（英文 26 字 / 中文 13 字）。

### 长歌词分页

不用滚动（切词难看、跳回突兀），改成按词边界分页翻转：

```javascript
const splitPages = (t) => {
  if (vw(t) <= FIXED_W) return [t];
  // 在 FIXED_W 视觉宽度内找最后一个空格断页
};
```

视觉宽度计算：中文算 2，其它算 1。

翻页速度跟本句时长走：

```javascript
per = lineMs / pages.length;
per = clamp(per, 1100, 3000);   // 太快看不清，太慢跟不上
```

## 十、最终结构

```
items: [
  prevBtn, playBtn, nextBtn,
  spacer(small),
  timeLabel,
  spacer(small),
  lyricBtn,
  spacer(small),
  lyricLabel,          ← 最后一项，宽度可变
]
```

参数：

```javascript
const FIXED_W = 26;    // 歌词区视觉宽度
const PAGE_MS = 1600;  // 默认页时长（自适应时被覆盖）
```

---

## 十一、第二轮：从分页改回跑马灯（2026-11-29）

第一版用「按词分页翻转」，用户反馈看着像在跳，要求改回连续滚动。

### 跑马灯的三个新坑

**坑 7：右对齐会让文字"往右缩着消失"**

为了消除短句右侧的空白，把歌词设成右对齐（flexible 放在歌词前）。结果：

```
y arms → arms → rms → s → （跳回开头）
```

滚动到句尾时剩余字数越来越少，label 变窄；右对齐意味着左边缘跟着往右跑。
视觉上就是文字一路向右收缩消失。

**跑马灯必须左对齐**——左边缘固定，字才是往左滑出去的。

代价是短句右侧留空，这是跑马灯的固有取舍。

**坑 8：字符宽度不能用 charCode > 255 判断**

```javascript
// ✗ 俄语西里尔字母也 > 255，被当成 2 格宽
w += ch.charCodeAt(0) > 255 ? 2 : 1;

// ✓ 按东亚宽字符范围判断
const isWide = (cp) =>
  (cp >= 0x1100 && cp <= 0x115F) ||   // 韩文字母
  (cp >= 0x2E80 && cp <= 0xA4CF) ||   // 中日韩部首~彝文
  (cp >= 0xAC00 && cp <= 0xD7A3) ||   // 韩文音节
  (cp >= 0xF900 && cp <= 0xFAFF) ||   // 兼容汉字
  (cp >= 0xFE30 && cp <= 0xFE6F) ||
  (cp >= 0xFF00 && cp <= 0xFF60) ||   // 全角
  (cp >= 0xFFE0 && cp <= 0xFFE6) ||
  (cp >= 0x1F300 && cp <= 0x1F9FF) || // emoji
  (cp >= 0x20000 && cp <= 0x3FFFD);
```

俄语歌词原来显示不全，就是因为宽度被高估，窗口里塞不进足够的字。

**坑 9：5 秒轮询会打断滚动**

日志抓到的证据：

```
pos=17
[NEW] ← 又重置
pos=0 → 1 → … → 6
[NEW] ← 每 5 秒一次，共 14 次
```

每 5 秒请求一次 `desktop-lyric:request-data`，渲染进程回传后歌词数组重建、索引归零，
`pickLine` 判断成"换行了"，滚动被重置回开头。永远滚不到底。

修法：文本相同就不重新初始化。

```javascript
const setLyric = (txt) => {
  if (t === tbState.fullText) return;
  ...
};
```

**坑 10：切歌后旧歌词残留**

新歌歌词还没加载时，上一首的 `fullText` 一直留着。

修法：在 `play-song-change` 里主动清空。

```javascript
clearLyric: () => {
  tbState.fullText = "";
  tbState.lines = [];
  tbState.idx = -1;
  lyricLabel.label = "♪";
}
```

**坑 11：时间单位误判**

```
c=859   d=250040  →  显示 14:19/4:10
c=5111  d=250040  →  显示 0:05/4:10   ← 才对
```

原判断 `if (c > 5000) 毫秒 else 秒`，歌曲开头 `currentTime` 只有 859 毫秒，
低于阈值被当成 859 秒 = 14:19。播到 5 秒后才纠正。

改成用 `duration` 判断，它稳定且量级明确：

```javascript
if (isFinite(d) && d > 1000) {
  tbState.isMs = d > 10000;   // 250040 → 毫秒
  tbState.dur = tbState.isMs ? d / 1000 : d;
}
```

**坑 12：`appendFileSync` 没导入，日志静默失败**

调试时加了一堆写日志的代码，结果文件一直不生成，误以为是代码没执行。

实际是 `appendFileSync` 不在 fs 的 import 列表里，抛 `ReferenceError`，
被外层的 `try/catch` 吞掉了。

排查这类"代码没执行"的假象，先确认依赖真的导入了。

## 十二、最终参数

```javascript
const MAX_W = 34;        // 歌词区视觉宽度（中文/日文/韩文算 2，其他算 1）
const STEP_MS = 280;     // 每格滚动间隔
const DWELL = 2;         // 滚完停顿格数（0.56 秒）
```

滚动规则：
- 宽度 ≤ 34 → 整句显示，不滚
- 宽度 > 34 → 从第 0 字开始滚，滚到只剩最后一字停 2 格，然后从头
- 不会出现整片空白
