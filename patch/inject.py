#!/usr/bin/env python3
"""
SPlayer Touch Bar 注入器

把 Touch Bar 支持注入到 SPlayer 的主进程代码里。

用法:
    # 1. 从 app.asar 解出主进程代码
    npx asar extract-file "/Applications/Splayer.app/Contents/Resources/app.asar" out/main/index.js

    # 2. 注入
    python3 inject.py index.js index.patched.js

    # 3. 打包回 asar
    python3 rebuild_asar.py app.asar.orig index.patched.js app.asar.new
"""
import sys, os

TB_BLOCK = r"""    // ===== TouchBar 注入 =====
    try {
      if (TouchBar) {
        const { TouchBarButton, TouchBarLabel, TouchBarSpacer } = TouchBar;
        const tbState = { playing: false, cur: 0, dur: 0, lines: [], idx: -1, isMs: true, fullText: "", scrollPos: 0, dwell: 0 };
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
        const lyricLabel = new TouchBarLabel({ label: "", textColor: "#C0C0C0" });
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
            let lineMs = 0;
            if (f >= 0 && L[f]) {
              if (Array.isArray(L[f].words) && L[f].words.length)
                txt = L[f].words.map(w => w.word || "").join("");
              else txt = L[f].text || L[f].content || "";
              const s0 = L[f].startTime || 0;
              const e0 = L[f].endTime || 0;
              if (e0 > s0) lineMs = e0 - s0;
            }
            setLyric(txt || "♪");
          }
        };

        // ===== 长歌词：跑马灯滚动 =====
        const MAX_W = 34;        // 歌词区视觉宽度（中文算 2）
        const STEP_MS = 280;     // 每格毫秒
        const DWELL = 2;         // 滚完停顿格数

        // 东亚宽字符判定（中文/日文/韩文/全角 才算 2，俄文等=1）
        const isWide = (cp) => {
          return (cp >= 0x1100 && cp <= 0x115F) ||   // 韩文字母
                 (cp >= 0x2E80 && cp <= 0xA4CF) ||   // 中日韩部首~彝文
                 (cp >= 0xAC00 && cp <= 0xD7A3) ||   // 韩文音节
                 (cp >= 0xF900 && cp <= 0xFAFF) ||   // 兼容汉字
                 (cp >= 0xFE30 && cp <= 0xFE6F) ||   // 兼容形式
                 (cp >= 0xFF00 && cp <= 0xFF60) ||   // 全角
                 (cp >= 0xFFE0 && cp <= 0xFFE6) ||
                 (cp >= 0x1F300 && cp <= 0x1F9FF) || // emoji
                 (cp >= 0x20000 && cp <= 0x3FFFD);   // 扩展区
        };
        const cw = (ch) => isWide(ch.codePointAt(0)) ? 2 : 1;

        // 视觉宽度
        const vw = (s) => {
          let w = 0;
          for (const ch of s) w += cw(ch);
          return w;
        };

        // 从 start 起取一屏（视觉宽度 MAX_W）
        const wnd = (t, start) => {
          let out = "", acc = 0, i = start;
          while (i < t.length && acc < MAX_W) {
            const ch = String.fromCodePoint(t.codePointAt(i));
            const w = cw(ch);
            if (acc + w > MAX_W) break;
            out += ch; acc += w; i += ch.length;
          }
          return out;
        };

        const setLyric = (txt) => {
          const t = txt || "♪";
          // 同一句不重复初始化（否则每 5 秒的数据刷新会把滚动打回开头）
          if (t === tbState.fullText) return;
          tbState.fullText = t;
          tbState.scrollPos = 0;
          tbState.dwell = 0;
          lyricLabel.label = (vw(t) <= MAX_W) ? t : wnd(t, 0);
        };

        // 常驻滚动定时器
        setInterval(() => {
          const t = tbState.fullText;
          if (!t) { lyricLabel.label = "♪"; return; }
          if (vw(t) <= MAX_W) { lyricLabel.label = t; return; }

          const pos = tbState.scrollPos;
          const total = t.length;

          // 滚到最后一个字就停，不让画面滚成空白
          if (pos < total - 1) {
            tbState.scrollPos = pos + 1;
            lyricLabel.label = wnd(t, pos + 1);
          } else if (tbState.dwell < DWELL) {
            tbState.dwell++;
          } else {
            tbState.scrollPos = 0;
            tbState.dwell = 0;
            lyricLabel.label = wnd(t, 0);
          }
        }, STEP_MS);

        const tbApi = {
          clearLyric: () => {
            tbState.fullText = "";
            tbState.scrollPos = 0;
            tbState.dwell = 0;
            tbState.lines = [];
            tbState.idx = -1;
            lyricLabel.label = "♪";
          },
          touchBar: new TouchBar({ items: [
            prevBtn, playBtn, nextBtn,
            new TouchBarSpacer({ size: "small" }),
            timeLabel,
            new TouchBarSpacer({ size: "small" }),
            lyricBtn,
            new TouchBarSpacer({ size: "small" }),
            lyricLabel,
            new TouchBarSpacer({ size: "flexible" }),
          ]}),
          setPlaying: (v) => { tbState.playing = !!v; playBtn.label = v ? "⏸" : "▶"; },
          setProgress: (c, d) => {
            if (!isFinite(c)) return;
            // 单位只看 duration（currentTime 在歌开头很小，会误判成秒）
            if (isFinite(d) && d > 1000) {
              tbState.isMs = d > 10000;
              tbState.dur = tbState.isMs ? d / 1000 : d;
            }
            tbState.cur = tbState.isMs ? c / 1000 : c;
            if (tbState.dur > 0) timeLabel.label = fmt(tbState.cur) + "/" + fmt(tbState.dur);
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

        // 定期请求歌词数据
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
"""

# ---------- 六处改动 ----------

EDITS = [
    (
        "electron import",
        'import require$$0$8, { app, screen, BrowserWindow, shell, ipcMain, dialog, nativeImage, Tray, Menu, nativeTheme, globalShortcut, powerSaveBlocker, session, net } from "electron";',
        'import require$$0$8, { app, screen, BrowserWindow, shell, ipcMain, dialog, nativeImage, Tray, Menu, nativeTheme, globalShortcut, powerSaveBlocker, session, net, TouchBar } from "electron";',
    ),
    (
        "主窗口挂载 TouchBar",
        """    if (!this.win) return null;
    this.win.loadURL(this.winURL);""",
        """    if (!this.win) return null;
""" + TB_BLOCK + """    this.win.loadURL(this.winURL);""",
    ),
    (
        "播放状态",
        """  ipcMain.on("media-update-play-state", (_, payload) => {
    if (!emi) return;""",
        """  ipcMain.on("media-update-play-state", (_, payload) => {
    if (globalThis.__splayerTouchBar && payload) {
      try { globalThis.__splayerTouchBar.setPlaying(payload.status === "Playing"); } catch (e) {}
    }
    if (!emi) return;""",
    ),
    (
        "播放进度",
        """    if (currentTime === void 0 || duration === void 0) return;
    socketService.broadcast({""",
        """    if (currentTime === void 0 || duration === void 0) return;
    if (globalThis.__splayerTouchBar) {
      try { globalThis.__splayerTouchBar.setProgress(currentTime, duration); } catch (e) {}
    }
    socketService.broadcast({""",
    ),
    (
        "歌词数据",
        """  ipcMain.on("desktop-lyric:update-data", (_, lyricData) => {
    const lyricWin = lyricWindow.getWin();""",
        """  ipcMain.on("desktop-lyric:update-data", (_, lyricData) => {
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
    const lyricWin = lyricWindow.getWin();""",
    ),
    (
        "切歌清空歌词",
        """  ipcMain.on("play-song-change", (_, options) => {
    socketService.broadcast({
      type: "song-change",""",
        """  ipcMain.on("play-song-change", (_, options) => {
    if (globalThis.__splayerTouchBar) {
      try { globalThis.__splayerTouchBar.clearLyric(); } catch (e) {}
    }
    socketService.broadcast({
      type: "song-change",""",
    ),
]


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1

    src_path, dst_path = sys.argv[1], sys.argv[2]

    if not os.path.exists(src_path):
        print(f"\u2717 \u627e\u4e0d\u5230 {src_path}")
        return 1

    code = open(src_path, encoding="utf-8").read()

    if "__splayerTouchBar" in code:
        print("! \u8fd9\u4e2a\u6587\u4ef6\u5df2\u7ecf\u6253\u8fc7\u8865\u4e01\u4e86")
        return 2

    for name, old, new in EDITS:
        if old not in code:
            print(f"\u2717 \u6539\u52a8\u300c{name}\u300d\u5b9a\u4f4d\u5931\u8d25")
            print("  \u76ee\u6807\u7248\u672c\u53ef\u80fd\u4e0d\u662f SPlayer 3.1.1")
            return 1
        code = code.replace(old, new, 1)
        print(f"\u2713 {name}")

    open(dst_path, "w", encoding="utf-8").write(code)
    print(f"\n\u2713 \u5df2\u5199\u5165 {dst_path} ({len(code)} \u5b57\u8282)")
    print(f"\n\u4e0b\u4e00\u6b65:")
    print(f"  python3 rebuild_asar.py app.asar.orig {dst_path} app.asar.new")
    return 0


if __name__ == "__main__":
    sys.exit(main())
