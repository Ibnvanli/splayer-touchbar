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
        const tbState = { playing: false, cur: 0, dur: 0, lines: [], idx: -1, isMs: true, fullText: "", pages: [], pageIdx: 0, pageMs: 1600 };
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
          if (!L || !L.length) { lyricLabel.label = padTo("♪"); return; }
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
            setLyric(txt || "♪", lineMs);
          }
        };

        // ===== 长歌词：按词分页翻转 =====
        const MAX_LEN = 34;        // 单页最多字符数
        const PAGE_MS = 1600;      // 默认每页停留（有句长时自适应）
        const FIXED_W = 26;        // 歌词区可用视觉宽度（中文算 2）

        // 视觉宽度
        const vw = (s) => {
          let w = 0;
          for (let i = 0; i < s.length; i++) {
            w += s.charCodeAt(i) > 255 ? 2 : 1;
          }
          return w;
        };

        // 只用截断，不补空格（歌词已在最右，补空格会被裁掉）
        const padTo = (s) => {
          const t = s || "";
          if (vw(t) <= FIXED_W) return t;
          let out = "", acc = 0;
          for (let i = 0; i < t.length; i++) {
            const cw = t.charCodeAt(i) > 255 ? 2 : 1;
            if (acc + cw > FIXED_W) break;
            out += t[i]; acc += cw;
          }
          return out;
        };

        // 按词边界切页
        const splitPages = (t) => {
          if (!t) return ["♪"];
          if (vw(t) <= FIXED_W) return [t];
          const pages = [];
          let rest = t.trim();
          let guard = 0;
          while (rest.length > 0 && guard++ < 20) {
            if (vw(rest) <= FIXED_W) { pages.push(rest); break; }
            // 在视觉宽度 FIXED_W 内找最后一个空格
            let acc = 0, cut = -1;
            for (let i = 0; i < rest.length; i++) {
              const cw = rest.charCodeAt(i) > 255 ? 2 : 1;
              if (acc + cw > FIXED_W) break;
              acc += cw;
              if (rest[i] === " ") cut = i;
            }
            if (cut <= 0) cut = Math.max(1, Math.floor(rest.length / 2));
            pages.push(rest.slice(0, cut).trim());
            rest = rest.slice(cut).trim();
          }
          return pages.length ? pages : [t];
        };

        let pageTimer = null;
        const setLyric = (txt, lineMs) => {
          const pages = splitPages(txt);
          tbState.fullText = txt;
          tbState.pages = pages;
          tbState.pageIdx = 0;

          // 单页直接显示
          if (pages.length === 1) {
            if (pageTimer) { clearInterval(pageTimer); pageTimer = null; }
            lyricLabel.label = padTo(pages[0]);
            return;
          }

          // 多页：按句长自适应翻页
          lyricLabel.label = padTo(pages[0]);
          if (pageTimer) { clearInterval(pageTimer); pageTimer = null; }
          let per = PAGE_MS;
          if (lineMs && lineMs > 0) {
            per = Math.round(lineMs / pages.length);
            if (per < 1100) per = 1100;
            if (per > 3000) per = 3000;
          }
          tbState.pageMs = per;
          pageTimer = setInterval(() => {
            if (!tbState.pages || tbState.pages.length <= 1) return;
            tbState.pageIdx = (tbState.pageIdx + 1) % tbState.pages.length;
            lyricLabel.label = padTo(tbState.pages[tbState.pageIdx]);
          }, per);
        };
        const tbApi = {
          touchBar: new TouchBar({ items: [
            prevBtn, playBtn, nextBtn,
            new TouchBarSpacer({ size: "small" }),
            timeLabel,
            new TouchBarSpacer({ size: "small" }),
            lyricBtn,
            new TouchBarSpacer({ size: "small" }),
            lyricLabel,
          ]}),
          setPlaying: (v) => { tbState.playing = !!v; playBtn.label = v ? "⏸" : "▶"; },
          setProgress: (c, d) => {
            if (!isFinite(c)) return;
            if (c > 5000) { tbState.isMs = true; tbState.cur = c / 1000; }
            else { tbState.isMs = false; tbState.cur = c; }
            if (isFinite(d) && d > 0) {
              tbState.dur = tbState.isMs ? d / 1000 : d;
            }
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

# ---------- 五处改动 ----------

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
        """  ipcMain.on("set-progress", (_, options) => {
    const { currentTime, duration } = options;
    if (currentTime === void 0 || duration === void 0) return;""",
        """  ipcMain.on("set-progress", (_, options) => {
    const { currentTime, duration } = options;
    if (currentTime === void 0 || duration === void 0) return;
    if (globalThis.__splayerTouchBar) {
      try { globalThis.__splayerTouchBar.setProgress(currentTime, duration); } catch (e) {}
    }""",
    ),
    (
        "歌词数据",
        """  ipcMain.on("desktop-lyric:update-data", (_, lyricData) => {
    const lyricWin = lyricWindow.getWin();
    if (!lyricData || !isWinAlive(lyricWin)) return;
    lyricWin.webContents.send("desktop-lyric:update-data", lyricData);
  });""",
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
    const lyricWin = lyricWindow.getWin();
    if (!lyricData || !isWinAlive(lyricWin)) return;
    lyricWin.webContents.send("desktop-lyric:update-data", lyricData);
  });""",
    ),
]


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1

    src_path = sys.argv[1]
    dst_path = sys.argv[2]

    if not os.path.exists(src_path):
        print(f"✗ 找不到 {src_path}")
        return 1

    code = open(src_path, encoding="utf-8").read()

    if "__splayerTouchBar" in code:
        print("! 这个文件已经打过补丁了")
        return 2

    for name, old, new in EDITS:
        if old not in code:
            print(f"✗ 改动「{name}」定位失败")
            print("  目标版本可能不是 SPlayer 3.1.1，请参考 docs/INJECT.md 手工注入")
            return 1
        code = code.replace(old, new, 1)
        print(f"✓ {name}")

    open(dst_path, "w", encoding="utf-8").write(code)
    print(f"\n✓ 已写入 {dst_path} ({len(code)} 字节)")
    print("\n下一步:")
    print(f"  python3 rebuild_asar.py app.asar.orig {dst_path} app.asar.new")
    return 0


if __name__ == "__main__":
    sys.exit(main())
