# 注入详解

一共六处改动。

- **自动**：`python3 patch/inject.py index.js index.patched.js`
- **手工**：按下面六节逐处改（换版本时用得上）

## 前提

```bash
npx asar extract-file "/Applications/Splayer.app/Contents/Resources/app.asar" out/main/index.js
```

## 改动 1：electron import 加 TouchBar

**查找**

```javascript
import require$$0$8, { app, screen, BrowserWindow, shell, ipcMain, dialog, nativeImage, Tray, Menu, nativeTheme, globalShortcut, powerSaveBlocker, session, net } from "electron";
```

**改成**

```javascript
import require$$0$8, { app, screen, BrowserWindow, shell, ipcMain, dialog, nativeImage, Tray, Menu, nativeTheme, globalShortcut, powerSaveBlocker, session, net, TouchBar } from "electron";
```

## 改动 2：fs import 加 appendFileSync（可选，仅调试用）

```javascript
// 查找
import require$$0$3, { existsSync, mkdirSync, readdirSync, statSync, unlinkSync, createReadStream } from "fs";

// 改成
import require$$0$3, { existsSync, mkdirSync, readdirSync, statSync, unlinkSync, createReadStream, appendFileSync } from "fs";
```

## 改动 3：在 MainWindow.create() 里挂 TouchBar

**查找**

```javascript
    if (!this.win) return null;
    this.win.loadURL(this.winURL);
```

**改成**（中间插入 TouchBar 初始化代码）

```javascript
    if (!this.win) return null;
    
    // ===== TouchBar 注入 =====
    try {
      if (TouchBar) {
        const { TouchBarButton, TouchBarLabel, TouchBarSpacer } = TouchBar;
        const tbState = { playing: false, cur: 0, dur: 0, lines: [], idx: -1, isMs: true };
        const sendCmd = (cmd) => {
          try {
            if (!this.win || this.win.isDestroyed()) return;
            const wc = this.win.webContents;
            if (cmd === "prev") wc.send("playPrev");
            else if (cmd === "next") wc.send("playNext");
            else if (cmd === "toggle") wc.send(tbState.playing ? "pause" : "play");
            else if (cmd === "toggle-desktop-lyric") wc.send("desktop-lyric:toggle");
          } catch (e) {}
        };
        const lyricLabel = new TouchBarLabel({ label: "♪", textColor: "#C0C0C0" });
        const timeLabel  = new TouchBarLabel({ label: "0:00", textColor: "#888888" });
        const prevBtn = new TouchBarButton({ label: "⏮", backgroundColor: "#2C2C2E", click: () => sendCmd("prev") });
        const playBtn = new TouchBarButton({ label: "▶", backgroundColor: "#0A84FF", click: () => sendCmd("toggle") });
        const nextBtn = new TouchBarButton({ label: "⏭", backgroundColor: "#2C2C2E", click: () => sendCmd("next") });
        const lyricBtn = new TouchBarButton({ label: "词", backgroundColor: "#2C2C2E", click: () => sendCmd("toggle-desktop-lyric") });
        const fmt = (s) => {
          if (!s || s < 0 || !isFinite(s)) return "0:00";
          const m = Math.floor(s / 60), ss = Math.floor(s % 60);
          return m + ":" + (ss < 10 ? "0" : "") + ss;
        };
        const pickLine = () => {
          const L = tbState.lines;
          if (!L || !L.length) { lyricLabel.label = "♪"; return; }
          const t = tbState.cur;
          let f = -1;
          for (let i = 0; i < L.length; i++) {
            let st = L[i].startTime || 0;
            if (tbState.isMs) st = st / 1000;
            if (st <= t + 0.3) f = i; else break;
          }
          if (f !== tbState.idx) {
            tbState.idx = f;
            let txt = "";
            if (f >= 0 && L[f]) {
              if (Array.isArray(L[f].words) && L[f].words.length)
                txt = L[f].words.map(w => w.word || "").join("");
              else txt = L[f].text || L[f].content || "";
            }
            lyricLabel.label = (txt || "♪").slice(0, 40);
          }
        };
        const tbApi = {
          touchBar: new TouchBar({ items: [
            prevBtn, playBtn, nextBtn,
            new TouchBarSpacer({ size: "small" }),
            lyricLabel,
            new TouchBarSpacer({ size: "flexible" }),
            timeLabel,
            new TouchBarSpacer({ size: "small" }),
            lyricBtn,
          ]}),
          setPlaying: (v) => { tbState.playing = !!v; playBtn.label = v ? "⏸" : "▶"; },
          setProgress: (c, d) => {
            if (!isFinite(c)) return;
            if (c > 5000) { tbState.isMs = true; tbState.cur = c / 1000; }
            else { tbState.isMs = false; tbState.cur = c; }
            if (isFinite(d) && d > 0) tbState.dur = tbState.isMs ? d / 1000 : d;
            if (tbState.dur > 0) timeLabel.label = fmt(tbState.cur) + " / " + fmt(tbState.dur);
            pickLine();
          },
          setLyrics: (lrc, yrc) => {
            const arr = (yrc && yrc.length) ? yrc : (lrc || []);
            tbState.lines = arr || [];
            tbState.idx = -1;
            pickLine();
          },
        };
        this.win.setTouchBar(tbApi.touchBar);
        globalThis.__splayerTouchBar = tbApi;

        // 定期请求歌词
        const reqLyrics = () => {
          try {
            if (this.win && !this.win.isDestroyed())
              this.win.webContents.send("desktop-lyric:request-data");
          } catch (e) {}
        };
        setTimeout(reqLyrics, 3000);
        setInterval(reqLyrics, 5000);
      }
    } catch (e) {}
    // ===== TouchBar 结束 =====
    
    this.win.loadURL(this.winURL);
```

## 改动 4：接播放状态和进度

**播放状态**（注意 `"Playing"` 是大写）

```javascript
// 查找
  ipcMain.on("media-update-play-state", (_, payload) => {
    if (!emi) return;

// 改成
  ipcMain.on("media-update-play-state", (_, payload) => {
    if (globalThis.__splayerTouchBar && payload) {
      try { globalThis.__splayerTouchBar.setPlaying(payload.status === "Playing"); } catch (e) {}
    }
    if (!emi) return;
```

**播放进度**（值是毫秒）

```javascript
// 查找
  ipcMain.on("set-progress", (_, options) => {
    const { currentTime, duration } = options;
    if (currentTime === void 0 || duration === void 0) return;

// 改成
  ipcMain.on("set-progress", (_, options) => {
    const { currentTime, duration } = options;
    if (currentTime === void 0 || duration === void 0) return;
    if (globalThis.__splayerTouchBar) {
      try { globalThis.__splayerTouchBar.setProgress(currentTime, duration); } catch (e) {}
    }
```

## 改动 5：接歌词数据

```javascript
// 查找
  ipcMain.on("desktop-lyric:update-data", (_, lyricData) => {
    const lyricWin = lyricWindow.getWin();
    if (!lyricData || !isWinAlive(lyricWin)) return;
    lyricWin.webContents.send("desktop-lyric:update-data", lyricData);
  });

// 改成
  ipcMain.on("desktop-lyric:update-data", (_, lyricData) => {
    if (globalThis.__splayerTouchBar && lyricData) {
      try {
        if (lyricData.lrcData || lyricData.yrcData)
          globalThis.__splayerTouchBar.setLyrics(lyricData.lrcData, lyricData.yrcData);
        if (typeof lyricData.currentTime === "number")
          globalThis.__splayerTouchBar.setProgress(lyricData.currentTime, 0);
        if (typeof lyricData.playStatus === "boolean")
          globalThis.__splayerTouchBar.setPlaying(lyricData.playStatus);
      } catch (e) {}
    }
    const lyricWin = lyricWindow.getWin();
    if (!lyricData || !isWinAlive(lyricWin)) return;
    lyricWin.webContents.send("desktop-lyric:update-data", lyricData);
  });
```

## 重建 asar

```bash
python3 rebuild2.py
cp app.asar.v2 "/Applications/Splayer.app/Contents/Resources/app.asar"
killall SPlayer; open -a Splayer
```

## 其他版本怎么办

如果 SPlayer 换了大版本，上面这些代码位置会变。定位方法：

```bash
# 找主窗口创建
grep -n "class MainWindow" index.js

# 找 IPC 通道
grep -n 'ipcMain.on("set-progress"' index.js
grep -n 'ipcMain.on("media-update-play-state"' index.js

# 找歌词请求通道
grep -n 'desktop-lyric:request-data' index.js
```

渲染进程那边要挖通道名：

```bash
npx asar extract app.asar extracted
grep -oE 'ipcRenderer\.on\("[^"]+"' extracted/out/renderer/assets/*.js | sort -u
```

## 改动 6：切歌时清空歌词

新歌歌词加载前，上一首的歌词会残留在 Touch Bar 上。

**查找**

```javascript
  ipcMain.on("play-song-change", (_, options) => {
    socketService.broadcast({
      type: "song-change",
```

**改成**

```javascript
  ipcMain.on("play-song-change", (_, options) => {
    if (globalThis.__splayerTouchBar) {
      try { globalThis.__splayerTouchBar.clearLyric(); } catch (e) {}
    }
    socketService.broadcast({
      type: "song-change",
```

`clearLyric` 方法定义在 TouchBar 的 tbApi 里。

## 验证注入是否成功

```bash
grep -c "__splayerTouchBar" index.patched.js    # 应 >= 9
grep -c "clearLyric" index.patched.js           # 应 >= 2
```
