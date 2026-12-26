# -*- coding: utf-8 -*-
"""
マスターデュエル 自動録画
  - マスターデュエル（masterduel.exe）が起動するのを待つ
  - 登録した「試合開始の合図」の画面が出たら録画開始
  - 「試合終了の合図」（WIN / LOSE など）が出たら、数秒後に録画を止めて保存
  - 1試合 = 1ファイル（mp4）
  F8 で手動の録画開始／停止もできる
"""
import os
import sys
import json
import time
import glob
import wave
import queue
import shutil
import ctypes
import datetime
import threading
import subprocess
import traceback
import re
import urllib.request



def _fatal(msg):
    """画面（tkinter）が使えないときでも、Windows のメッセージで知らせて、ログにも残す"""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "md_recorder_log.txt"), "a", encoding="utf-8") as f:
            f.write(datetime.datetime.now().strftime("%m/%d %H:%M:%S ") + msg + "\n")
    except Exception:
        pass
    try:
        ctypes.windll.user32.MessageBoxW(None, msg, "MD録画", 0x10)
    except Exception:
        print(msg)


try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
except Exception as _e:
    _fatal("Python に「画面を出す部品（tcl/tk）」が入っていないので、MD録画を開けません。\n\n"
           "Python を入れなおしてください：\n"
           "設定 → アプリ → インストールされているアプリ →「Python 3.13」→ 変更（または アンインストール）\n"
           "→ もう一度「MD録画.bat」を開く（自動で入れなおします）\n\n"
           f"（くわしく：{_e!r}）")
    sys.exit(1)

APP_NAME = "MD録画"
APP_VERSION = "2026-12-26 18:50"
HANDTRAPS = ["増G", "ドロバ", "うらら", "わらし", "うさぎ", "しぐれ", "マグナ",  # 誘発タグのボタン（3文字でそろえる）
             "ヴェーラ", "無限泡", "ニビル", "フワロス", "プルリア", "ガンマ", "抹殺",
             "インパ", "パージ", "ドミズパ", "DDク", "墓守看"]  # 抹殺〜ドミズパ＝魔法・罠
HT_NONE = "なし"  # 誘発を1枚も見なかった試合（空＝記録していない、とは分けて考える）
HT_OLD = {"増殖G": "増G", "ヴェラ": "ヴェーラ", "クロウ": "DDク", "看視者": "墓守看", "墓森看": "墓守看"}  # 前の名前 → 今の名前
# 増G＝増殖するG／マグナ＝深淵の獣マグナムート／墓守看＝墓守の看視者／抹殺＝抹殺の指名者／うらら＝灰流うらら／わらし＝屋敷わらし／
# うさぎ＝幽鬼うさぎ／ヴェーラ＝エフェクト・ヴェーラー／ニビル＝原始生命態ニビル／無限泡＝無限泡影／しぐれ＝朔夜しぐれ／
# DDク＝D.D.クロウ／ガンマ＝PSYフレームギア・γ／パージ＝ドミナス・パージ／インパ＝ドミナス・インパルス／
# フワロス・プルリア：ユーザーがつけた呼び方のまま
# ドミズパ＝ドミナス・スパイク（3文字でなくてもいい、と言われたもの：抹殺・ヴェーラ・ドミズパ）
UPDATE_URL = "https://raw.githubusercontent.com/osumoutarou-ops/md-recorder/refs/heads/main/md_recorder.pyw"  # 新しい版を取りに行く場所
APP_DIR = os.path.dirname(os.path.abspath(__file__))
SUB_DIR = "中身"  # MD録画.bat 以外は、このフォルダにまとめる
if __name__ == "__main__" and os.path.basename(APP_DIR) != SUB_DIR \
        and os.path.exists(os.path.join(APP_DIR, SUB_DIR, "md_recorder.pyw")):
    # 前の場所（フォルダのいちばん上）から起動されたとき：「中身」のほうを起動しなおす
    subprocess.Popen([sys.executable, os.path.join(APP_DIR, SUB_DIR, "md_recorder.pyw")] + sys.argv[1:],
                     cwd=os.path.join(APP_DIR, SUB_DIR))
    sys.exit(0)
TOP_DIR = os.path.dirname(APP_DIR) if os.path.basename(APP_DIR) == SUB_DIR else APP_DIR  # MD録画.bat がある場所
CONF_PATH = os.path.join(APP_DIR, "md_recorder_設定.json")
TPL_DIR = os.path.join(APP_DIR, "md_recorder_画面")
LOG_PATH = os.path.join(APP_DIR, "md_recorder_log.txt")
GAME_EXE = "masterduel.exe"
ICON_PATH = os.path.join(APP_DIR, "md_recorder.ico")
RESULT_CSV = os.path.join(APP_DIR, "md_recorder_戦績.csv")
MOVE_NAMES = ["md_recorder_設定.json", "md_recorder_戦績.csv", "md_recorder_log.txt", "md_recorder.ico",
              "md_recorder_初期設定.json", "md_recorder_画面"]


def move_into_sub():
    """前の版でフォルダのいちばん上にあったものを「中身」へ移す。移したものの名前を返す"""
    moved = []
    if TOP_DIR == APP_DIR:
        return moved
    for name in MOVE_NAMES:
        src, dst = os.path.join(TOP_DIR, name), os.path.join(APP_DIR, name)
        try:
            if not os.path.exists(src):
                continue
            if os.path.isdir(src) and os.path.isdir(dst):  # 合図の画像フォルダ：中身をまぜる
                for f in os.listdir(src):
                    if not os.path.exists(os.path.join(dst, f)):
                        shutil.move(os.path.join(src, f), os.path.join(dst, f))
                if not os.listdir(src):
                    os.rmdir(src)
            elif not os.path.exists(dst):
                shutil.move(src, dst)
            moved.append(name)
        except Exception:
            pass
    old = os.path.join(TOP_DIR, "md_recorder.pyw")  # 前の場所のソフトは消す（中身のほうを使う）
    try:
        if os.path.exists(old):
            os.remove(old)
            moved.append("md_recorder.pyw")
    except Exception:
        pass
    return moved

RESULT_LABEL = {"none": "", "win": "勝ち", "lose": "負け", "draw": "引き分け", "replay": "リプレイ", "training": "トレーニング", None: "?"}
# 勝率に数えない種類（合図の result → 戦績の「種類」）
EXTRA_KINDS = {"replay": "リプレイ", "training": "トレーニング"}
KIND_ICON = {"リプレイ": "🎞", "トレーニング": "🏋"}
DECK_PH = "🤖 自動判別"  # 自分のデッキの欄が空＝デッキを自動で判別する（一覧の「🤖 自動判別」を選んでも空になる）
OPP_PH = "選択してください"  # 相手の欄が空のときにうすく出す文字  # デッキの欄が空のときにうすく出す文字
EVENT_NAMES = ("イベント", "デュエルトライアル")  # 前の版で「その他」として登録した、この名前の合図は「イベント」にする
# モードの合図（result → 戦績の「モード」）
MODE_LABEL = {"rank": "ランク", "dc": "DC", "event": "イベント", "room": "ルームマッチ", "other": "その他"}
MODE_ICON = {"ランク": "🏆", "DC": "🎖", "イベント": "🎪", "ルームマッチ": "🏠", "その他": "🎲", "リプレイ": "🎞", "トレーニング": "🏋"}
# コイントスの合図（result → 戦績の「コイントス」）
TURN_LABEL = {"win": "勝ち", "lose": "負け"}
ORDER_LABEL = {"first": "先攻", "second": "後攻"}
ORDER_MARGIN = 0.02  # 先攻と後攻の似かたがこれより近いときは、どちらとも決めない
YELLOW_MIN = 0.75     # 黄色い文字の形がこれ以上似ていたら先攻／後攻と決める
YELLOW_MARGIN = 0.10  # 先攻と後攻の黄色い文字の似かたの差がこれより小さいときは決めない  # 先攻・後攻の合図（result → 戦績の「先後」）
KIND_END_MIN = 0.85  # リプレイ／トレーニング終了の合図は、きびしさがこれより低くてもこれ以上似ていないと反応しない
WATCH_INTERVAL = 0.14  # 見張り中に画面を見る間かく（秒）。試合中は 0.03 秒ごと
NEAR_MISS = 0.12   # 勝ち負けの合図がきびしさにこれだけ届かなくても、ほかに結果がなければ使う
VAGUE_END_WAIT = 8  # 勝敗のつかない終わりの合図（FINISHED など）のあと、勝ち負けの画面を何秒待つか
TURN_BEFORE_SEC = 120  # 録画が始まる前、何秒以内に見たコイントスの合図を使うか
TURN_DURING_SEC = 60   # 録画が始まってから何秒までに見たコイントスの合図を使うか
# モードは「最後に通ったモードの画面」を覚えておいて、そのあとの録画すべてにつける
IS_WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WIN else 0

try:
    import numpy as np
    from PIL import Image, ImageTk
    import mss
    import psutil
except ImportError as _e:  # 部品が足りないとき
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror(APP_NAME, f"必要な部品が足りません：{_e.name}\n\n「MD録画.bat」から起動してください（足りない部品を自動で入れます）。")
    sys.exit(1)

if IS_WIN:
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    _H = wintypes.HWND
    user32.IsWindowVisible.argtypes = [_H]
    user32.IsWindow.argtypes = [_H]
    user32.IsIconic.argtypes = [_H]
    user32.GetWindowThreadProcessId.argtypes = [_H, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClientRect.argtypes = [_H, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [_H, ctypes.POINTER(wintypes.POINT)]
    gdi32 = ctypes.windll.gdi32
    user32.GetDC.argtypes = [_H]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [_H, wintypes.HDC]
    user32.PrintWindow.argtypes = [_H, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 4)]
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


# ------------------------------------------------------------ ログ・設定
def log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(datetime.datetime.now().strftime("%m/%d %H:%M:%S ") + msg + "\n")
        if os.path.getsize(LOG_PATH) > 2_000_000:
            os.replace(LOG_PATH, LOG_PATH + ".old")
    except Exception:
        pass


def videos_dir():
    """Windowsが覚えている「ビデオ」フォルダ（OneDriveや別ドライブに移していてもそこ）"""
    if IS_WIN:
        try:
            class GUID(ctypes.Structure):
                _fields_ = [("D1", ctypes.c_uint32), ("D2", ctypes.c_uint16), ("D3", ctypes.c_uint16), ("D4", ctypes.c_ubyte * 8)]
            g = GUID(0x18989B1D, 0x99B5, 0x455B, (ctypes.c_ubyte * 8)(0x84, 0x1C, 0xAB, 0x7C, 0x74, 0xE4, 0xDD, 0xFC))  # FOLDERID_Videos
            p_ = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p_)) == 0 and p_.value:
                v = p_.value
                ctypes.windll.ole32.CoTaskMemFree(p_)
                return v
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Videos")


def default_save_dir():
    return os.path.join(videos_dir(), "マスターデュエル録画")


DEFAULT_CONF = {
    "save_dir": default_save_dir(),
    "fps": 30,
    "capture": "window",       # window（ゲーム画面だけ・裏でもOK） / gdigrab（ふつう） / ddagrab（軽い）
    "capture_v2": True,
    "audio": False,
    "after_end_sec": 2,        # 終わりの合図のあと何秒録るか
    "before_end_ignore_sec": 3,  # 録画開始から何秒は終わりの合図を無視するか
    "max_minutes": 60,
    "threshold": 0.80,
    "one_match_only": False,
    "rec_replay": True,    # リプレイも録画する
    "rec_training": True,  # トレモも録画する
    "results_autoclose": True,  # 戦績画面は、ほかをクリックしたら閉じる
    "handtrap_tags": False,     # 誘発タグを使う（使いたい人だけ）
    "handtraps": HANDTRAPS,  # 誘発タグのボタン（3文字でそろえる）
    "max_gb": 100,         # 保存先の動画の合計の上限（GB）。0（空）は上限なし
    "rec_rank": True,      # ランクを録画する（しないときは戦績だけ）
    "rec_dc": True,        # DCを録画する（しないときは戦績だけ）
    "autostart": True,
    "paused": False,
    "audio_offset": 0.0,
    "encoder": None,
    "templates": [],
    "deck": "",
    "result_note": os.path.join(APP_DIR, "MD戦績.md"),
}


PRESET_CONF_PATH = os.path.join(APP_DIR, "md_recorder_初期設定.json")
# 配るときに初期設定として渡す項目（保存先・デッキ・戦績ノートなど、その人だけのものは入れない）
SHARE_KEYS = ("fps", "capture", "audio", "after_end_sec", "before_end_ignore_sec", "max_minutes",
              "threshold", "one_match_only", "autostart", "audio_offset", "rec_replay", "rec_training",
              "rec_rank", "rec_dc")  # 保存先の上限は配らない（もらった人ははじめの 100GB）
# 自分のデッキ・自分で足した相手のデッキ名は配らない（相手の候補は OPP_PRESET がソフトに入っている）


def load_conf():
    conf = dict(DEFAULT_CONF)
    try:
        with open(PRESET_CONF_PATH, encoding="utf-8") as f:
            pre = json.load(f)
        conf.update({k: v for k, v in pre.items() if k in SHARE_KEYS})
    except Exception:
        pass
    saved = {}
    try:
        with open(CONF_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        conf.update(saved)
    except Exception:
        pass
    for e in conf.get("templates", []):  # 前の版で「その他」として登録したイベントの合図は「イベント」に
        if e.get("kind") == "mode" and e.get("result") == "other" and e.get("name") in EVENT_NAMES:
            e["result"] = "event"
    conf.pop("opp_decks", None)  # 前の版の「自分で入れた相手の名前」の一覧は使わない（戦績にある名前を出す）
    if not saved.get("max_gb_v2"):  # 上限のはじめの値を 100GB にした（前の版で入った 0 も 100 に）
        if not saved.get("max_gb"):
            conf["max_gb"] = 100
        conf["max_gb_v2"] = True
    if saved.get("before_end_ignore_sec", 3) >= 20:  # 前の版の20秒は長すぎた（トレモの短い試合を見落とす）
        conf["before_end_ignore_sec"] = 3
    if not saved.get("capture_v2"):  # 古い設定からの引っ越し：ウィンドウだけ録る方式にする
        conf["capture"] = "window"
        conf["capture_v2"] = True
    return conf


def save_conf(conf):
    try:
        tmp = CONF_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(conf, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CONF_PATH)
    except Exception as e:
        log(f"設定の保存に失敗: {e}")


# ------------------------------------------------------------ ffmpeg
def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    la = os.environ.get("LOCALAPPDATA", "")
    pats = [
        os.path.join(la, "Microsoft", "WinGet", "Links", "ffmpeg.exe"),
        os.path.join(la, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "**", "bin", "ffmpeg.exe"),
        os.path.join(la, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "bin", "ffmpeg.exe"),
        r"C:\ffmpeg\bin\ffmpeg.exe",
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "ffmpeg", "bin", "ffmpeg.exe"),
        os.path.join(APP_DIR, "ffmpeg.exe"),
    ]
    for pat in pats:
        hits = glob.glob(pat, recursive=True)
        if hits:
            return sorted(hits)[-1]
    return None


CAP_LABELS = {"window": "ゲーム画面だけ（裏でもOK）", "gdigrab": "画面から（ふつう）", "ddagrab": "画面から（軽い）"}

ENCODERS = ["h264_nvenc", "h264_amf", "h264_qsv", "libx264"]


def encoder_args(enc, fps):
    g = ["-g", str(int(fps) * 2)]
    if enc == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0"] + g
    if enc == "h264_amf":
        return ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp", "-qp_i", "21", "-qp_p", "23"] + g
    if enc == "h264_qsv":
        return ["-c:v", "h264_qsv", "-global_quality", "23"] + g
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"] + g


def pick_encoder(ffmpeg):
    """実際に1コマ作ってみて、動いたエンコーダーを使う（GPUのものを優先）"""
    for enc in ENCODERS:
        try:
            r = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=320x240:r=30",
                 "-frames:v", "5", "-pix_fmt", "yuv420p"] + encoder_args(enc, 30) + ["-f", "null", "-"],
                capture_output=True, timeout=20, creationflags=NO_WINDOW)
            if r.returncode == 0:
                log(f"エンコーダー: {enc}")
                return enc
        except Exception:
            pass
    return "libx264"


# ------------------------------------------------------------ Windows まわり
def find_game_pid():
    for p in psutil.process_iter(["name", "pid"]):
        try:
            if (p.info["name"] or "").lower() == GAME_EXE:
                return p.info["pid"]
        except Exception:
            pass
    return None


def find_window_of_pid(pid):
    if not IS_WIN:
        return None
    best = [None, 0]
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lp):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            wpid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid:
                r = wintypes.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(r))
                area = (r.right - r.left) * (r.bottom - r.top)
                if area > best[1]:
                    best[0], best[1] = hwnd, area
        except Exception:
            pass
        return True

    user32.EnumWindows(proc_t(cb), 0)
    return best[0]


def client_rect(hwnd):
    """ゲーム画面（枠を除いた中身）の画面上の位置 (x, y, w, h)"""
    if not IS_WIN or not hwnd or not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
        return None
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    w, h = r.right - r.left, r.bottom - r.top
    if w < 200 or h < 150:
        return None
    return (pt.x, pt.y, w, h)


def monitor_list():
    mons = []
    if not IS_WIN:
        return mons
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, hdc, prect, lp):
        r = prect.contents
        mons.append((r.left, r.top, r.right, r.bottom))
        return True

    user32.EnumDisplayMonitors(None, None, proc_t(cb), 0)
    # 0番目をメインのモニターにする（ddagrab の並びに近づける）
    mons.sort(key=lambda m: (0 if (m[0] == 0 and m[1] == 0) else 1))
    return mons


def clip_to_screens(crect):
    """ゲーム画面が画面の外にはみ出していたら、見えている部分だけにする"""
    x, y, w, h = crect
    if IS_WIN:
        best = None
        for (l, t, r, b) in monitor_list():
            ix0, iy0, ix1, iy1 = max(x, l), max(y, t), min(x + w, r), min(y + h, b)
            if ix1 > ix0 and iy1 > iy0:
                area = (ix1 - ix0) * (iy1 - iy0)
                if best is None or area > best[0]:
                    best = (area, ix0, iy0, ix1 - ix0, iy1 - iy0)
        if best and (best[3], best[4]) != (w, h):
            log(f"ゲーム画面が画面からはみ出しているので、見えている部分だけ録ります {crect} -> {best[1:]}")
            x, y, w, h = best[1:]
    return x, y, max(2, w), max(2, h)


def window_image(hwnd):
    """ウィンドウの中身を直接もらう（ほかのウィンドウが上に重なっていてもOK）。だめなら None"""
    if not IS_WIN or not hwnd or user32.IsIconic(hwnd):
        return None
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w < 200 or h < 150:
        return None
    hdc = user32.GetDC(hwnd)
    if not hdc:
        return None
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mem, bmp)
    img = None
    try:
        if user32.PrintWindow(hwnd, mem, 3):  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
            bi = BITMAPINFO()
            bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bi.bmiHeader.biWidth = w
            bi.bmiHeader.biHeight = -h
            bi.bmiHeader.biPlanes = 1
            bi.bmiHeader.biBitCount = 32
            buf = ctypes.create_string_buffer(w * h * 4)
            if gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0) == h:
                img = Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, hdc)
    if img is not None:
        # 真っ黒なら、うまくもらえなかったとみなす
        small = np.asarray(img.resize((64, 36)), dtype=np.float32)
        if small.max() < 8:
            return None
    return img


def game_image(sct, hwnd, crect):
    """見分け用のゲーム画面。まずウィンドウから直接、だめなら画面から"""
    img = window_image(hwnd)
    if img is not None:
        return img
    if crect:
        return grab(sct, *crect)
    return None


def grab(sct, x, y, w, h):
    shot = sct.grab({"left": int(x), "top": int(y), "width": int(w), "height": int(h)})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


# ------------------------------------------------------------ 画面の見分け
MAX_TPL_SIDE = 160
SEARCH_PAD = 3     # テンプレートの大きさで、上下に何ピクセルずれても探すか
SEARCH_PAD_X = 14  # 左右（文字がすべって出てくる演出でも当たるように広め）


class Template:
    def __init__(self, entry):
        self.entry = entry
        self.kind = entry["kind"]
        self.name = entry.get("name", "")
        self.result = entry.get("result")  # win / lose / draw / None
        if self.kind == "mode" and self.result == "other" and self.name in EVENT_NAMES:
            self.result = "event"  # 前の版で「その他」として登録したイベントの合図
        self.ysig = None
        if self.kind == "order":  # 先攻・後攻は黄色い文字の形も覚えておく
            try:
                self.ysig = yellow_sig(Image.open(os.path.join(TPL_DIR, entry["file"])))
            except Exception:
                self.ysig = None
        self.rect = entry["rect"]  # 画面の大きさに対する割合 [x0, y0, x1, y1]
        # ネットの配信のスクショなど、自分の画面と少しずれた画像で登録した合図は、広めに・大きさを変えながら探す
        self.wide = bool(entry.get("wide") or entry.get("name") in ("デュエルトライアル", "イベント", "レート戦"))
        img = Image.open(os.path.join(TPL_DIR, entry["file"])).convert("L")
        s = min(1.0, MAX_TPL_SIDE / max(img.size))
        tw, th = max(8, round(img.size[0] * s)), max(8, round(img.size[1] * s))
        self.arr = np.asarray(img.resize((tw, th), Image.BILINEAR), dtype=np.float32)
        self.tw, self.th = tw, th
        t = self.arr - self.arr.mean()
        self.tn = float(np.sqrt((t * t).sum()))
        self.tz = t

    def score_from_region(self, region_gray):
        """region_gray: 少し広めに切り出したもの。いちばん似ている位置の似かた（-1〜1）を返す"""
        from numpy.lib.stride_tricks import sliding_window_view
        H, W = region_gray.shape
        if H < self.th or W < self.tw:
            return -1.0
        win = sliding_window_view(region_gray, (self.th, self.tw))  # (縦の位置, 横の位置, th, tw)
        if self.tn < 1e-3:  # 真っ白など、模様がない合図
            d = np.abs(win - self.arr).mean(axis=(2, 3))
            return float(1.0 - d.min() / 255.0)
        z = win - win.mean(axis=(2, 3), keepdims=True)
        num = np.einsum("ijkl,kl->ij", z, self.tz)
        den = np.sqrt(np.einsum("ijkl,ijkl->ij", z, z)) * self.tn
        sc = np.where(den > 1e-3, num / np.maximum(den, 1e-6), 0.0)
        return float(sc.max())

    def score(self, img):
        """img: ゲーム画面全体（PIL）"""
        return self.score_at(img, self.rect)

    def score_at(self, img, rect):
        """この合図の絵を、ほかの場所（rect）で探したときの似かた"""
        cw, ch = img.size
        x0, y0, x1, y1 = rect
        rw, rh = (x1 - x0) * cw, (y1 - y0) * ch
        if rw < 2 or rh < 2:
            return 0.0
        sx, sy = self.tw / rw, self.th / rh
        if self.wide:
            px, py = max(SEARCH_PAD_X, 0.35 * self.tw) / sx, max(SEARCH_PAD, 0.5 * self.th) / sy
        else:
            px, py = SEARCH_PAD_X / sx, SEARCH_PAD / sy
        gx0 = max(0, x0 * cw - px)
        gy0 = max(0, y0 * ch - py)
        gx1 = min(cw, x1 * cw + px)
        gy1 = min(ch, y1 * ch + py)
        part = img.crop((int(gx0), int(gy0), int(max(gx0 + 1, gx1)), int(max(gy0 + 1, gy1)))).convert("L")
        best = -1.0
        for k in ((0.86, 0.93, 1.0, 1.07, 1.15) if self.wide else (1.0,)):  # 広めに探す合図は大きさも少し変えて
            nw = max(self.tw, round((gx1 - gx0) * sx * k))
            nh = max(self.th, round((gy1 - gy0) * sy * k))
            arr = np.asarray(part.resize((nw, nh), Image.BILINEAR), dtype=np.float32)
            best = max(best, self.score_from_region(arr))
        return best


# ------------------------------------------------------------ 盤面のマス（相手のカードを探す場所）
# 1600x900 の画面での、相手のカードのまん中と大きさ（カードにぴったり。マットが変わっても同じ場所）
# 奥の列ほど小さく、まん中に寄って見える。モンスターは守備表示だと横向きになるので、横向きの四角も持つ
# （相手のカードは上下さかさまに見える）
BOARD_BASE = (1600, 900)
OPP_ZONES = ([(f"魔法罠{i + 1}", x, 148, 74, 92, None) for i, x in enumerate((534, 667, 800, 933, 1066))] +
             [(f"モンスター{i + 1}", x, 268, 94, 120, (132, 84)) for i, x in enumerate((521, 661, 800, 939, 1078))] +
             [("フィールド魔法", 1201, 264, 72, 98, None),
              ("エクストラ左", 659, 411, 94, 128, (136, 90)), ("エクストラ右", 942, 411, 96, 128, (136, 90))])


def opp_zone_rects(lying=False):
    """相手のマス：[(名前, (x0, y0, x1, y1) 画面に対する割合)]。lying=True は守備表示（横向き）の四角"""
    W0, H0 = BOARD_BASE
    out = []
    for n, cx, cy, w, h, alt in OPP_ZONES:
        if lying:
            if not alt:
                continue
            w, h = alt
        out.append((n, ((cx - w / 2) / W0, (cy - h / 2) / H0, (cx + w / 2) / W0, (cy + h / 2) / H0)))
    return out


def emz_owner(img, name):
    """エクストラモンスターゾーンのカードがどちらのものか。
    攻撃力の数字が、カードの上に出ていれば相手・下に出ていれば自分。カードがなければ None"""
    W0, H0 = BOARD_BASE
    cx = {"エクストラ左": 659, "エクストラ右": 942}[name]
    a = np.asarray(img.convert("RGB").resize(BOARD_BASE, Image.BILINEAR), dtype=np.int16)

    def white(y0, y1):
        r = a[y0:y1, cx - 60:cx + 60]
        return float((r.min(axis=2) > 200).mean())
    up, dn = white(322, 350), white(470, 498)
    if max(up, dn) < 0.03:
        return None
    return "相手" if up > dn else "自分"


def yellow_sig(im):
    """黄色い文字（「先攻」「後攻」）の形だけを取り出して、大きさをそろえた形にする。黄色がなければ None"""
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mk = (r > 170) & (g > 150) & (b < 110) & (r - b > 90)
    ys, xs = np.where(mk)
    if len(xs) < 30:
        return None
    c = mk[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    z = np.asarray(Image.fromarray((c * 255).astype(np.uint8)).resize((48, 24), Image.BILINEAR), dtype=np.float32)
    z = z - z.mean()
    n = float(np.sqrt((z * z).sum()))
    return z / n if n > 0 else None


def to_recycle_bin(path):
    """ファイルをごみ箱へ移す（Windows）。できたら True"""
    if not IS_WIN:
        return False

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = os.path.abspath(path) + "\0"
    op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ごみ箱へ・確認なし・進行表示なし・エラー表示なし
    r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return r == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)


def load_templates(conf):
    out = []
    for e in conf.get("templates", []):
        try:
            out.append(Template(e))
        except Exception as ex:
            log(f"合図の画像を読めませんでした {e.get('file')}: {ex}")
    return out


# ------------------------------------------------------------ 合図を書き出す・読みこむ・配る
# ------------------------------------------------------------ デッキの自動判別
# 中身\デッキ画像 にある、ニューロンのデッキ画像（かゲームのデッキ画面のスクショ）をカード1枚ずつに切り分けて覚え、
# 試合中に相手と自分の場のカードを見て、どのデッキかを当てる
DECK_DIR = os.path.join(APP_DIR, "デッキ画像")
DECK_INDEX = "一覧.json"  # ファイル名 → デッキ名（同じデッキの画像が何枚あってもよい）
DECK_CACHE = "_覚えたカード.npz"
DECK_CACHE_VER = 3
ART_SIZE = 40  # カードの絵をこの大きさにそろえて比べる
ART_NEURON = (0.096, 0.16, 0.904, 0.70)  # カードの中の絵の場所（ニューロンの画像・場のカード）
ART_GAME = (0.10, 0.17, 0.93, 0.72)  # ゲームのデッキ画面のカード
MATCH_MIN, MATCH_GAP = 0.65, 0.20  # この似かた以上で、ほかのカードより0.2以上高ければ「そのカード」
# 自分の場（下半分。カードはまっすぐ見える）。1600x900 での、カードのまん中と大きさ
MY_ZONES = ([(f"自魔法罠{i + 1}", x, 715, 90, 120, None) for i, x in enumerate((500, 650, 800, 950, 1100))] +
            [(f"自モンスター{i + 1}", x, 558, 96, 132, (140, 96)) for i, x in enumerate((508, 654, 800, 946, 1092))] +
            [("自フィールド魔法", 382, 557, 84, 112, None)])


def art_vec(arr, af=ART_NEURON):
    """カードの画像（numpy 配列）から絵の部分を切り出し、比べるための形（明るさをそろえた小さな絵）にする"""
    h, w = arr.shape[:2]
    a = arr[int(af[1] * h):int(af[3] * h), int(af[0] * w):int(af[2] * w)]
    if a.shape[0] < 8 or a.shape[1] < 8:
        return None
    v = np.asarray(Image.fromarray(np.ascontiguousarray(a)).resize((ART_SIZE, ART_SIZE), Image.BOX), dtype=np.float32)
    v -= v.mean(axis=(0, 1))
    n = float(np.sqrt((v * v).sum()))
    return v / n if n > 0 else v


def split_neuron(im):
    """ニューロンのデッキ画像 → [(x0, y0, x1, y1, エクストラか)]。
    「メインデッキ」「エクストラデッキ」の水色のわくを目じるしに、1段10枚・段の間かく154（幅1080のとき）で数える"""
    im = im.convert("RGB")
    W, H = im.size
    s = W / 1080.0
    a = np.asarray(im).astype(np.int16)
    cy = ((a[:, :, 2] > 180) & (a[:, :, 1] > 160) & (a[:, :, 0] < 210)).mean(axis=1)
    lines = []
    for y in range(H):
        if cy[y] > 0.6:
            if lines and y - lines[-1][1] <= 2:
                lines[-1][1] = y
            else:
                lines.append([y, y])
    heads = []
    for t, b in zip(lines, lines[1:]):
        mid = a[int(t[1] + 8 * s):int(b[0] - 8 * s), int(500 * s):int(1000 * s)]
        if 36 * s <= b[0] - t[1] <= 52 * s and t[1] - t[0] < 8 * s and b[1] - b[0] < 8 * s and mid.size and mid.mean() < 70:
            heads.append((t[0], b[1]))  # 中が暗い紺色＝見出しのわく（ペンデュラムのカードの帯とまちがえない）
    cells = []
    for i, (ht, hb) in enumerate(heads):
        top = hb + 5 * s
        end = heads[i + 1][0] if i + 1 < len(heads) else H
        extra = i >= 1  # 2つ目の見出しから下はエクストラデッキ
        k = 0
        while top + 154 * s * k + 140 * s <= end + 6 * s:
            y0 = top + 154 * s * k
            k += 1
            got = 0
            for c in range(10):
                x0 = (4 + 108 * c) * s
                blk = a[int(y0 + 5 * s):int(y0 + 140 * s), int(x0 + 5 * s):int(x0 + 95 * s)]
                if blk.size and blk.mean() > 70 and blk.std() > 30:
                    cells.append((int(x0), int(y0), int(x0 + 104 * s), int(y0 + 152 * s), extra))
                    got += 1
            if got == 0:
                break
    return cells


def split_game(im):
    """ゲームのデッキ画面のスクショ → [(x0, y0, x1, y1, エクストラか)]。明るい帯（段）を、カードの形で等分する"""
    g = np.asarray(im.convert("L")).astype(np.int16)
    H, W = g.shape
    py = (g > 45).mean(axis=1)
    rows = []
    i = 0
    while i < H:
        if py[i] > 0.25:
            j = i
            while j < H and py[j] > 0.25:
                j += 1
            rows.append((i, j))
            i = j
        else:
            i += 1
    hs = [b - a_ for a_, b in rows if b - a_ >= H * 0.06]
    if not hs:
        return []
    hm = float(np.median(hs))
    rows = [(a_, b) for a_, b in rows if abs((b - a_) - hm) <= 0.15 * hm]
    boxes = []
    cut = None  # 段のあいだが大きくあいたところから下がエクストラ
    for (a0, b0), (a1, b1) in zip(rows, rows[1:]):
        if a1 - b0 > 0.5 * hm:
            cut = a1
    for y0, y1 in rows:
        h = y1 - y0
        px = g[y0 + 4:y1 - 4].mean(axis=0)
        xs = np.where(px > 45)[0]
        if len(xs) == 0:
            continue
        segs = []
        st = pv = xs[0]
        for x in xs[1:]:
            if x - pv > 8:
                segs.append((st, pv + 1))
                st = x
            pv = x
        segs.append((st, pv + 1))
        for x0, x1 in segs:
            n = int(round((x1 - x0) / (0.66 * h + 2)))
            if n < 1:
                continue
            p = (x1 - x0) / n
            for k in range(n):
                boxes.append((int(x0 + k * p), y0, int(x0 + (k + 1) * p - 2), y1, bool(cut and y0 >= cut)))
    return boxes


def deck_name_of_file(fn, index):
    """ファイル名からデッキ名（一覧.json にあればそれ）。例：02_光と闇の儀式_ディアベル.jpg → 光と闇の儀式（ディアベル）"""
    if fn in index:
        return index[fn]
    b = os.path.splitext(fn)[0]
    b = re.sub(r"^\d+_", "", b)
    b = re.sub(r"_\d+$", "", b)  # 同じデッキの2枚目（_2）
    if "_" in b:
        b = b.replace("_", "（", 1) + "）"
    return b


class DeckDB:
    """覚えたカード：同じ絵はまとめて1つにし、どのデッキに何枚入っているかを持つ"""

    def __init__(self):
        self.ready = False
        self.arts = None  # (カード数, 40, 40, 3)
        self.cnt = []  # カードごとの {デッキ名: 枚数}
        self.extra = []  # カードごとに、エクストラデッキのカードか
        self.size = {}  # デッキ名 → 枚数
        self.lock = threading.Lock()

    def files(self):
        try:
            return sorted(f for f in os.listdir(DECK_DIR) if f.lower().endswith((".jpg", ".jpeg", ".png")))
        except Exception:
            return []

    def load(self):
        try:
            self._load()
        except Exception:
            log("デッキの画像を読めません: " + traceback.format_exc(limit=2))

    def _load(self):
        fs = self.files()
        if not fs:
            with self.lock:
                self.ready = False
            return
        try:
            with open(os.path.join(DECK_DIR, DECK_INDEX), encoding="utf-8") as f:
                index = json.load(f)
        except Exception:
            index = {}
        sig = json.dumps([DECK_CACHE_VER, [(f, os.path.getsize(os.path.join(DECK_DIR, f)), deck_name_of_file(f, index)) for f in fs]],
                         ensure_ascii=False)
        cache = os.path.join(DECK_DIR, DECK_CACHE)
        try:
            z = np.load(cache, allow_pickle=False)
            if str(z["sig"]) == sig:
                meta = json.loads(str(z["meta"]))
                with self.lock:
                    self.arts = z["arts"].astype(np.float32)
                    self.cnt, self.extra, self.size = meta["cnt"], meta["extra"], meta["size"]
                    self.ready = True
                log(f"デッキの判別：{len(self.size)}デッキ・{len(self.cnt)}種類のカードを読みました（覚えておいた分）")
                return
        except Exception:
            pass
        t0 = time.time()
        vecs, owner, ext = [], [], []
        for fn in fs:
            name = deck_name_of_file(fn, index)
            try:
                im = Image.open(os.path.join(DECK_DIR, fn)).convert("RGB")
            except Exception:
                continue
            game = fn.lower().endswith(".png") and not split_neuron(im)
            cells = split_game(im) if game else split_neuron(im)
            a = np.asarray(im)
            for x0, y0, x1, y1, ex in cells:
                v = art_vec(a[y0:y1, x0:x1], ART_GAME if game else ART_NEURON)
                if v is not None:
                    vecs.append(v)
                    owner.append(name)
                    ext.append(ex)
        if not vecs:
            return
        A = np.stack(vecs).reshape(len(vecs), -1)
        sim = A @ A.T
        uid = [-1] * len(vecs)
        reps = []
        for i in range(len(vecs)):  # 似かた0.85以上は同じカード
            for j in reps:
                if sim[i, j] > 0.85:
                    uid[i] = uid[j]
                    break
            else:
                uid[i] = len(reps)
                reps.append(i)
        cnt = [dict() for _ in reps]
        extra = [True for _ in reps]
        size = {}
        for i, u in enumerate(uid):
            cnt[u][owner[i]] = cnt[u].get(owner[i], 0) + 1
            if not ext[i]:
                extra[u] = False
            size[owner[i]] = size.get(owner[i], 0) + 1
        arts = np.stack([vecs[i] for i in reps])
        with self.lock:
            self.arts, self.cnt, self.extra, self.size = arts, cnt, extra, size
            self.ready = True
        try:
            np.savez_compressed(cache, arts=arts.astype(np.float16), sig=np.array(sig),
                                meta=np.array(json.dumps({"cnt": cnt, "extra": extra, "size": size}, ensure_ascii=False)))
        except Exception:
            pass
        log(f"デッキの判別：{len(size)}デッキ・{len(reps)}種類のカードを覚えました（{time.time() - t0:.1f}秒）")


def _identify(self, card):
    """場のカード1枚（まっすぐに直した numpy 配列）→ (いちばん似ているカード番号, 似かた, ほかのカードでいちばんの似かた)"""
    with self.lock:
        arts = self.arts
    if arts is None:
        return None
    h, w = card.shape[:2]
    A = arts.reshape(len(arts), -1)
    best = None
    cw0, ch0 = (ART_NEURON[2] - ART_NEURON[0]) * w, (ART_NEURON[3] - ART_NEURON[1]) * h
    for sc in (0.94, 1.0, 1.06):  # 少し大きさと位置をずらしながら比べる
        cw, ch = cw0 * sc, ch0 * sc
        for dx in (-3, 0, 3):
            for dy in (-3, 0, 3):
                x0 = ART_NEURON[0] * w + (cw0 - cw) / 2 + dx
                y0 = ART_NEURON[1] * h + (ch0 - ch) / 2 + dy
                a = card[int(max(0, y0)):int(y0 + ch), int(max(0, x0)):int(x0 + cw)]
                if a.shape[0] < 8 or a.shape[1] < 8:
                    continue
                s_ = A @ art_vec(a, (0, 0, 1, 1)).reshape(-1)
                best = s_ if best is None else np.maximum(best, s_)
    if best is None:
        return None
    k = int(best.argmax())
    top = float(best[k])
    best[k] = -1.0
    return k, top, float(best.max()) if len(best) > 1 else 0.0


DeckDB.identify = _identify

DECK_DB = DeckDB()


def guess_deck(db, seen):
    """まだ決めきれないときの「いちばんそれらしいデッキ」（仮）。カードが1枚も見えていなければ None"""
    if not seen or not db.ready:
        return None
    ll = {}
    for d, n in db.size.items():
        ll[d] = sum(math.log((db.cnt[g].get(d, 0) + (0.2 if db.extra[g] else 0.05)) / n) for g in seen)
    o = sorted(ll.items(), key=lambda kv: -kv[1])
    close = [d for d, x in o if o[0][1] - x < math.log(2)]  # 2倍以内で並んでいるデッキ
    fam = close[0].split("（")[0]
    if len(close) > 1 and all(d.split("（")[0] == fam for d in close):
        return fam
    if len(close) > 3:
        return None  # 候補が多すぎる（共通のカードしか見えていない）
    return "・".join(close[:2]) if len(close) > 1 else close[0]


def judge_deck(db, seen):
    """見えたカード（カード番号の集まり）から、どのデッキか。返り値：デッキ名 / なかまの名前 / None（分からない）
    ・そのカードが各デッキに何枚入っているかで、いちばんそれらしいデッキを選ぶ（2番目の5倍以上なら決める）
    ・エクストラデッキのカード（いろいろなデッキに入る）は弱い決め手。エクストラのカード1枚だけでは決めない
    ・光と闇の儀式（巳剣）と（ブラマジ）のように型ちがいで決めきれないときは「光と闇の儀式」まで"""
    if not seen or not db.ready:
        return None
    strong = len(seen) >= 2 or not all(db.extra[g] for g in seen)
    if not strong:
        return None
    ll = {}
    for d, n in db.size.items():
        s = 0.0
        for g in seen:
            eps = 0.2 if db.extra[g] else 0.05
            s += math.log((db.cnt[g].get(d, 0) + eps) / n)
        ll[d] = s
    o = sorted(ll.items(), key=lambda kv: -kv[1])
    if len(o) == 1 or o[0][1] - o[1][1] >= math.log(5):
        return o[0][0]
    close = [d for d, x in o if o[0][1] - x < math.log(5)]
    fam = close[0].split("（")[0]
    if all("（" in d and d.split("（")[0] == fam for d in close):
        return fam
    return None


class AutoDeck(threading.Thread):
    """試合中に、ときどき（1秒に1回くらい）場のカードを見て、相手と自分のデッキを判別する"""

    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.q = queue.Queue(maxsize=1)
        self.reset()

    def reset(self):
        self.gen = getattr(self, "gen", 0) + 1
        self.seen = {"opp": {}, "me": {}}  # カード番号 → 見た回数
        self.sigs = {}  # マスごとの、前に見た小さな絵（変わったときだけ調べなおす）
        self.verdict = {"opp": None, "me": None}
        self.guess = {"opp": None, "me": None}  # 決まるまでの候補（仮）
        self.last = 0.0

    def feed(self, img):
        """見張りから試合中の画面をもらう（調べているあいだに来た画面は捨てる）"""
        now = time.time()
        if img is None or now - self.last < 1.0 or not DECK_DB.ready:
            return
        self.last = now
        try:
            self.q.put_nowait((self.gen, img))
        except queue.Full:
            pass

    def run(self):
        while True:
            gen, img = self.q.get()
            if gen != self.gen:
                continue
            try:
                self.look(gen, img)
            except Exception:
                log("デッキの判別でエラー: " + traceback.format_exc(limit=2))

    def zones(self):
        W0, H0 = BOARD_BASE
        for n, cx, cy, w, h, alt in OPP_ZONES:
            side = "opp" if not n.startswith("エクストラ") else None
            yield n, side, True, (cx, cy, w, h), alt
        for n, cx, cy, w, h, alt in MY_ZONES:
            yield n, "me", False, (cx, cy, w, h), alt

    def look(self, gen, img):
        W, H = img.size
        if abs(W / H - 16 / 9) > 0.05:
            return  # 画面の形がちがうと、マスの場所がずれる
        a = np.asarray(img.convert("RGB"))
        W0, H0 = BOARD_BASE
        sx, sy = W / W0, H / H0
        changed = set()
        for n, side, flip, (cx, cy, w, h), alt in self.zones():
            if side is None:  # エクストラモンスターゾーン：持ち主を見分ける
                o = emz_owner(img, n)
                if o is None:
                    self.sigs.pop(n, None)
                    continue
                side, flip = ("opp", True) if o == "相手" else ("me", False)
            for lying in ((False, True) if alt else (False,)):
                ww, hh = alt if lying else (w, h)
                crop = a[int((cy - hh / 2) * sy):int((cy + hh / 2) * sy), int((cx - ww / 2) * sx):int((cx + ww / 2) * sx)]
                if crop.size == 0 or crop.std() < 20:
                    continue  # 何もない（暗い画面など）
                key = (n, lying)
                small = np.asarray(Image.fromarray(crop).convert("L").resize((12, 12), Image.BOX), dtype=np.float32)
                prev = self.sigs.get(key)
                if prev is not None and np.abs(prev - small).mean() < 6:
                    continue  # 前と同じカード
                self.sigs[key] = small
                cards = []
                if lying:  # 守備表示：横向きのカードを縦に直す（向きはどちらか分からないので両方）
                    cards = [np.rot90(crop, 1), np.rot90(crop, 3)]
                else:
                    cards = [crop[::-1, ::-1] if flip else crop]
                for c in cards:
                    r = DECK_DB.identify(np.ascontiguousarray(c))
                    if r and r[1] >= MATCH_MIN and r[1] - r[2] >= MATCH_GAP:
                        if gen != self.gen:
                            return
                        self.seen[side][r[0]] = self.seen[side].get(r[0], 0) + 1
                        changed.add(side)
                        break
        for side in changed:
            v = judge_deck(DECK_DB, set(self.seen[side]))
            g_ = None if v else guess_deck(DECK_DB, set(self.seen[side]))
            if v != self.verdict[side] or g_ != self.guess[side]:
                if v and v != self.verdict[side]:
                    log(f"デッキの判別：{'相手' if side == 'opp' else '自分'}は「{v}」（見えたカード {len(self.seen[side])}枚）")
                self.verdict[side] = v
                self.guess[side] = g_
                self.app.inbox.put(("autodeck", side, v, len(self.seen[side]), g_))


import math
import zipfile
import hashlib

PRESET_NAME = "合図.json"
SIGNAL_KEYS = ("kind", "name", "result", "rect", "wide")


def signal_set(conf):
    """配る用の合図の一覧（自分のパソコンだけの情報は入れない）"""
    return {"version": 1, "threshold": conf.get("threshold", 0.80),
            "templates": [dict({k: e.get(k) for k in SIGNAL_KEYS}, file=e["file"]) for e in conf.get("templates", [])]}


def export_signals(conf, zip_path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(PRESET_NAME, json.dumps(signal_set(conf), ensure_ascii=False, indent=2))
        for e in conf.get("templates", []):
            p = os.path.join(TPL_DIR, e["file"])
            if os.path.exists(p):
                z.write(p, e["file"])


def _file_hash(data):
    return hashlib.sha1(data).hexdigest()


def import_signals(conf, get_bytes, preset, replace):
    """preset: 合図.json の中身。get_bytes(file) で画像を読む。足した数を返す"""
    os.makedirs(TPL_DIR, exist_ok=True)
    if replace:
        conf["templates"] = []
    have = set()
    for e in conf.get("templates", []):
        try:
            with open(os.path.join(TPL_DIR, e["file"]), "rb") as f:
                have.add(_file_hash(f.read()))
        except Exception:
            pass
    added = 0
    for e in preset.get("templates", []):
        try:
            data = get_bytes(e["file"])
        except Exception:
            continue
        h = _file_hash(data)
        if h in have:
            continue  # 同じ合図はもうある
        name = os.path.basename(e["file"])
        dst = os.path.join(TPL_DIR, name)
        if os.path.exists(dst):
            with open(dst, "rb") as f:
                same = _file_hash(f.read()) == h
            if not same:
                stem, ext = os.path.splitext(name)
                name = f"{stem}_{h[:6]}{ext}"
                dst = os.path.join(TPL_DIR, name)
        with open(dst, "wb") as f:
            f.write(data)
        conf["templates"].append(dict({k: e.get(k) for k in SIGNAL_KEYS}, file=name))
        have.add(h)
        added += 1
    if preset.get("threshold") and (replace or not conf.get("templates_imported")):
        conf["threshold"] = preset["threshold"]
    conf["templates_imported"] = True
    return added


def import_signals_zip(conf, zip_path, replace):
    with zipfile.ZipFile(zip_path) as z:
        names = {os.path.basename(n): n for n in z.namelist()}
        if PRESET_NAME not in names:
            raise ValueError("合図のファイルではありません（合図.json が入っていません）")
        preset = json.loads(z.read(names[PRESET_NAME]).decode("utf-8"))
        return import_signals(conf, lambda f: z.read(names[os.path.basename(f)]), preset, replace)


def load_bundled_signals(conf):
    """配られたフォルダで初めて起動したとき、同じフォルダに入っている合図を使う"""
    if conf.get("templates"):
        return 0
    p = os.path.join(TPL_DIR, PRESET_NAME)
    if not os.path.exists(p):
        return 0
    try:
        with open(p, encoding="utf-8") as f:
            preset = json.load(f)

        def get_bytes(fn):
            with open(os.path.join(TPL_DIR, os.path.basename(fn)), "rb") as fh:
                return fh.read()
        conf["templates"] = []
        # 同じフォルダにあるのでコピーはいらない：一覧だけ作る
        for e in preset.get("templates", []):
            if os.path.exists(os.path.join(TPL_DIR, os.path.basename(e["file"]))):
                conf["templates"].append(dict({k: e.get(k) for k in SIGNAL_KEYS}, file=os.path.basename(e["file"]),
                                              shared=True))  # 配られた合図（あとで配る人の変更に合わせる）
        if preset.get("threshold"):
            conf["threshold"] = preset["threshold"]
        conf["templates_imported"] = True
        save_conf(conf)
        return len(conf["templates"])
    except Exception:
        log("同梱の合図を読めません: " + traceback.format_exc())
        return 0


README_TEXT = """マスターデュエル 自動録画（MD録画）

■ これは何？
マスターデュエルの試合が始まったら自動で録画を始めて、終わったら止めて保存するソフトです。
勝ち負けも自動で記録します（リプレイ・トレーニングは勝率に数えません）。
試合の始まり・終わりを見分ける「合図」は登録済みなので、すぐ使えます。

■ 必要なもの
Windows 10 / 11 だけ。Python と ffmpeg（録画に使う道具）は、はじめて「MD録画.bat」を開いたときに
入っていなければ自動で入れます（数分かかります。黒い画面が閉じるまで待ってください）。
ふつうは再起動はいりません。「再起動してください」と出たときだけ、パソコンを再起動してからもう一度開いてください。
録画は「ビデオ」フォルダの中の「マスターデュエル録画」フォルダに保存されます（なければ自動で作ります）。

うまく入らなかったときだけ、手で入れてください：
  ・Python 3：https://www.python.org/ から（入れるとき「Add python.exe to PATH」にチェック）
  ・ffmpeg：スタートボタンを右クリック →「ターミナル」で  winget install Gyan.FFmpeg  と入力して Enter

■ 使い方
1. このフォルダを好きな場所に置く（デスクトップなど）
2. 「MD録画.bat」をダブルクリック（最初だけ Python・ffmpeg・部品を入れるので数分かかります）
   （「中身」フォルダにはソフト本体や設定・戦績が入っています。さわらなくてOK）
3. マスターデュエルを起動して、ふつうに対戦するだけ。録画は ビデオ\\マスターデュエル録画 に保存されます
   ・F8 でいつでも手動で録画開始／停止
   ・× を押すと時計の横のアイコンになって、裏で見張りを続けます（終わるときはアイコンを右クリック →「終了」）
   ・最初から「PC起動時に自動で立ち上げる」がオンです（いらなければチェックを外す）
   ・最初は PCの音は録りません（録りたいときは「PCの音も録る」にチェック）
   ・「タスクバー用ショートカットを作る」→ スタートで「MD録画」を検索 → 右クリック →「タスクバーにピン留めする」

■ うまく反応しないとき
・ゲームは 16:9 の画面（1920×1080、1600×900 など）で使ってください。
・画面に出る「似かた」の数字を見て、「合図のきびしさ」を少し下げてみる。
・それでもだめなら、自分のゲーム画面で合図を登録しなおす（「ゲーム画面を撮って登録」）。
・困ったら「中身」フォルダの md_recorder_log.txt を見せてください。
"""


def make_distribution(conf, zip_path):
    """配る用のzip：ソフト＋合図だけ（設定・戦績・ログ・録画は入れない）"""
    root = "MD録画"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        sub = f"{root}/{SUB_DIR}"  # MD録画.bat と「はじめに読んでね」以外は「中身」フォルダへ
        z.write(os.path.abspath(__file__), f"{sub}/md_recorder.pyw")
        bat = os.path.join(TOP_DIR, "MD録画.bat")
        if os.path.exists(bat):
            z.write(bat, f"{root}/MD録画.bat")
        ico = make_icon()
        if ico and os.path.exists(ico):
            z.write(ico, f"{sub}/md_recorder.ico")
        z.writestr(f"{sub}/md_recorder_初期設定.json",
                   json.dumps({k: conf.get(k) for k in SHARE_KEYS}, ensure_ascii=False, indent=2))
        z.writestr(f"{sub}/md_recorder_画面/{PRESET_NAME}", json.dumps(signal_set(conf), ensure_ascii=False, indent=2))
        for e in conf.get("templates", []):
            p = os.path.join(TPL_DIR, e["file"])
            if os.path.exists(p):
                z.write(p, f"{sub}/md_recorder_画面/{e['file']}")
        z.writestr(f"{root}/はじめに読んでね.txt", README_TEXT.replace("\n", "\r\n").encode("utf-8-sig"))


# ------------------------------------------------------------ 戦績
import csv

CSV_FIELDS = ["No", "日付", "時刻", "結果", "試合時間", "デッキ", "相手デッキ", "動画", "種類", "モード", "コイントス", "先後", "決まり手", "メモ", "誘発", "アーカイブ", "記録時刻"]


def stamp_of(r):
    """並べたりカウントリセットと比べたりする時刻（秒まで）"""
    return r.get("記録時刻") or f"{r.get('日付', '')} {r.get('時刻', '')}:00"


def order_of(r):
    """先攻／後攻（わからなければ空）"""
    t = r.get("先後") or ""
    return t if t in ("先攻", "後攻") else ""


def turn_of(r):
    """コイントスの勝ち／負け（わからなければ空）"""
    t = r.get("コイントス") or ""
    return t if t in ("勝ち", "負け") else ""


def coin_mark(r):
    t = turn_of(r)
    return f"🪙 {t}" if t else ""


def mode_of(r):
    """ランク／DC／リプレイ／トレーニング。わからないときだけ「その他」"""
    if is_replay(r):
        return kind_of(r)  # リプレイ・トレーニング
    m = r.get("モード") or ""
    return m if m in ("ランク", "DC", "イベント", "ルームマッチ", "その他") else "その他"


def mode_mark(r):
    m = mode_of(r)
    return f"{MODE_ICON[m]} {m}" if m else ""


def is_replay(r):
    """対戦以外（リプレイ・トレーニング）なら True"""
    return (r.get("種類") or "") in KIND_ICON


def kind_of(r):
    k = r.get("種類") or ""
    return k if k in KIND_ICON else "対戦"


def result_mark(r):
    """一覧に出す結果の文字"""
    base = {"勝ち": "⭕ 勝ち", "負け": "❌ 負け", "引き分け": "△ 引き分け"}.get(r.get("結果"), r.get("結果") or "?")
    if is_replay(r):
        res = r.get("結果")
        k = kind_of(r)
        return f"{KIND_ICON[k]} {k}" + (f"（{res}）" if res in ("勝ち", "負け", "引き分け") else "")
    return base


def is_final_win(r):
    """ファイナルブロー（ダイレクトアタック）で勝った試合"""
    return r.get("決まり手") == "ファイナルブロー" and r.get("結果") == "勝ち" and not is_replay(r)


def read_results():
    rows = []
    try:
        with open(RESULT_CSV, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                rows.append(r)
    except FileNotFoundError:
        pass
    except Exception:
        log("戦績CSVを読めません: " + traceback.format_exc())
    if any(not (r.get("No") or "").strip() for r in rows):  # 通し番号のない記録に番号をつける（古い順）
        n = max([int(r["No"]) for r in rows if (r.get("No") or "").strip().isdigit()] + [last_no()])
        for r in rows:
            if not (r.get("No") or "").strip().isdigit():
                n += 1
                r["No"] = str(n)
        try:
            write_results(rows)
            save_last_no(n)
        except Exception:
            log("通し番号を書けません: " + traceback.format_exc())
    return rows


NO_FILE = os.path.join(APP_DIR, "md_recorder_番号.txt")  # これまでにつけたいちばん大きい通し番号（消しても使いまわさない）


def last_no():
    try:
        return int(open(NO_FILE, encoding="utf-8").read().strip() or 0)
    except Exception:
        return 0


def save_last_no(n):
    try:
        if n > last_no():
            with open(NO_FILE, "w", encoding="utf-8") as f:
                f.write(str(n))
    except Exception:
        log("通し番号を覚えられません: " + traceback.format_exc())


def check_update(conf):
    """新しい版があれば、自分（md_recorder.pyw）を入れかえる。
    入れかえたら新しい版の名前、新しくなければ ""、見に行かない・失敗なら None を返す"""
    url = (UPDATE_URL or conf.get("update_url") or "").strip()  # ふつうはソフトに書きこんだ場所
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MDRecorder", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
        text = data.decode("utf-8-sig")
        m = re.search(r'^APP_VERSION = "([^"]+)"', text, re.M)
        if not m or APP_NAME not in text:
            log("更新：取ってきたファイルが MD録画 ではないので、入れかえません")
            return None
        remote = m.group(1)
        me = os.path.abspath(__file__)
        try:  # もう入れかえてある（再起動まだ）ときは、ファイルのほうの版でくらべる
            m2 = re.search(r'^APP_VERSION = "([^"]+)"', open(me, encoding="utf-8").read(), re.M)
            disk = m2.group(1) if m2 else APP_VERSION
        except Exception:
            disk = APP_VERSION
        if remote <= max(APP_VERSION, disk):
            return ""  # もう最新（自分のほうが新しいときもふくむ）
        compile(text, "md_recorder.pyw", "exec")  # こわれていないか
        shutil.copy2(me, me + ".bak")  # 前の版をとっておく
        tmp = me + ".new"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, me)
        log(f"更新：新しい版（{remote}）に入れかえました（前の版は md_recorder.pyw.bak）")
        return remote
    except Exception:
        log("更新を確認できません: " + traceback.format_exc(limit=1))
        return None


OWNER_MARK = os.path.join(APP_DIR, "配る人.txt")  # このファイルがあるパソコンは「配る人」（合図を取りに行かない）


COUNT_URL = "https://github.com/osumoutarou-ops/md-recorder/releases/download/count/"  # 使っている人の数を数える場所（GitHubのリリース）
COUNT_PATH = os.path.join(APP_DIR, "_数え.json")


def count_ping():
    """使っている人の数を数えるため、GitHubのリリースの小さなファイルを取る（名前などは何も送らない）。
    first.txt＝そのパソコンで初めて1回だけ（入れた人の数）／daily.txt＝1日1回（その日に使った人の数）。配る人のパソコンでは数えない"""
    if os.path.exists(OWNER_MARK):
        return
    try:
        with open(COUNT_PATH, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    today = time.strftime("%Y-%m-%d")
    todo = ([] if st.get("first") else ["first"]) + ([] if st.get("day") == today else ["daily"])
    for name in todo:
        try:
            req = urllib.request.Request(COUNT_URL + name + ".txt", headers={"User-Agent": "MDRecorder"})
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read()
            if name == "first":
                st["first"] = today
            else:
                st["day"] = today
        except Exception:
            pass
    try:
        with open(COUNT_PATH, "w", encoding="utf-8") as f:
            json.dump(st, f)
    except Exception:
        pass


def fetch_signals():
    """GitHub に置いた合図（signals/合図.json と画像）を取ってくる。
    返り値：(一覧, {ファイル名: 画像のバイト}) か None"""
    if not UPDATE_URL or os.path.exists(OWNER_MARK):
        return None
    base = UPDATE_URL.rsplit("/", 1)[0] + "/signals/"
    try:
        def get(name):
            req = urllib.request.Request(base + urllib.request.quote(name),
                                         headers={"User-Agent": "MDRecorder", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read()
        remote = json.loads(get(PRESET_NAME).decode("utf-8-sig"))
        have = {os.path.basename(e.get("file", "")) for e in remote.get("templates", [])}
        imgs = {}
        for fn in have:
            if fn and not os.path.exists(os.path.join(TPL_DIR, fn)):
                imgs[fn] = get(fn)
        return remote, imgs
    except Exception:
        log("合図の更新を確認できません: " + traceback.format_exc(limit=1))
        return None


def merge_signals(conf, remote, imgs):
    """取ってきた合図を自分の合図にまぜる。
    配る人が足した合図は足して、配る人が消した合図（前に配られたもの）は消す。自分で登録した合図はそのまま。
    変わった数を返す"""
    os.makedirs(TPL_DIR, exist_ok=True)
    for fn, data in imgs.items():
        with open(os.path.join(TPL_DIR, os.path.basename(fn)), "wb") as f:
            f.write(data)
    rlist = [e for e in remote.get("templates", []) if e.get("file")]
    rfiles = {os.path.basename(e["file"]): e for e in rlist}
    mine = conf.setdefault("templates", [])
    changed = 0
    keep = []
    for e in mine:
        fn = os.path.basename(e.get("file", ""))
        if fn in rfiles:
            r = rfiles[fn]
            new = dict(e, **{k: r.get(k) for k in SIGNAL_KEYS}, shared=True)
            if new != e:
                changed += 1
            keep.append(new)
        elif e.get("shared"):
            changed += 1  # 配る人が消した合図
        else:
            keep.append(e)  # 自分で登録した合図
    have = {os.path.basename(e.get("file", "")) for e in keep}
    for fn, r in rfiles.items():
        if fn not in have and os.path.exists(os.path.join(TPL_DIR, fn)):
            keep.append(dict({k: r.get(k) for k in SIGNAL_KEYS}, file=fn, shared=True))
            changed += 1
    conf["templates"] = keep
    return changed


def fetch_decks():
    """GitHub に置いたデッキの画像（decks/）を取ってきて、中身\\デッキ画像 を同じにする。変わったら True"""
    if not UPDATE_URL or os.path.exists(OWNER_MARK):
        return False
    base = UPDATE_URL.rsplit("/", 1)[0] + "/decks/"
    try:
        def get(name):
            req = urllib.request.Request(base + urllib.request.quote(name),
                                         headers={"User-Agent": "MDRecorder", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        files = json.loads(get("_files.json").decode("utf-8-sig"))  # ファイル名 → sha1
        os.makedirs(DECK_DIR, exist_ok=True)
        changed = False
        for fn, sha in files.items():
            fn = os.path.basename(fn)
            lp = os.path.join(DECK_DIR, fn)
            try:
                with open(lp, "rb") as f:
                    same = hashlib.sha1(f.read()).hexdigest() == sha
            except Exception:
                same = False
            if not same:
                data = get(fn)
                with open(lp + ".tmp", "wb") as f:
                    f.write(data)
                os.replace(lp + ".tmp", lp)
                changed = True
        for fn in os.listdir(DECK_DIR):  # 配る人が消した画像は消す
            if fn.lower().endswith((".jpg", ".jpeg", ".png", ".json")) and fn not in files:
                os.remove(os.path.join(DECK_DIR, fn))
                changed = True
        if changed:
            log("デッキの判別：デッキの画像を新しくしました")
        return changed
    except Exception:
        log("デッキの画像の更新を確認できません: " + traceback.format_exc(limit=1))
        return False


def is_archived(r):
    """アーカイブした試合（戦績画面にふだんは出さない・数えない）"""
    return (r.get("アーカイブ") or "").strip() == "1"


def no_text(r):
    """通し番号の表示（No.00001）"""
    v = (r.get("No") or "").strip()
    return f"No.{int(v):05d}" if v.isdigit() else ""


OPP_PRESET = [  # 相手のデッキの候補（Claude のドキュメント「相手デッキの候補」の順。デッキの自動判別で出る名前もふくむ）
    "光と闇の儀式", "光と闇の儀式（巳剣）", "光と闇の儀式（烙印）", "光と闇の儀式（ブラマジ）", "光と闇の儀式（ディアベル）",
    "光と闇の儀式（閃刀姫）", "ドラゴンテイル", "三幻魔", "閃刀姫", "ヤミー", "エルフーン", "リシド", "M∀LICE", "獄神", "六花",
    "十二絢嵐", "ドゥームズ", "破械", "道化の一座", "アルトメギア", "烙印", "VSK9", "天盃龍", "磁石の戦士", "ブリッツクリーク",
    "妖精伝姫", "ティアラメンツ", "巳剣", "巳剣ライゼ", "ウィッチクラフト", "召喚獣", "ブルーアイズ", "ラビュリンス", "月光",
    "オルフェゴール", "列車", "シンクロン", "竜剣士", "幻影騎士団", "レッド・デーモン", "覇王魔術師", "HERO", "ジェムナイト",
    "白き森", "エニアクラフト", "ライトロード", "天気", "ドラグマ", "空牙団K9",
]
OPP_LAST = ["その他", "不明"]  # いつもいちばん下


def opp_names(conf, rows=None):
    """相手のデッキ名の候補：環境のTier順 → 自分で入れた名前 → その他・不明"""
    rows = read_results() if rows is None else rows
    names = list(OPP_PRESET)
    # 自分で入れた名前は、戦績に記録されたものだけ候補に出す（打ちかけの文字などが候補に残らないように）
    extra = [(r.get("相手デッキ") or "").strip() for r in rows]
    for n in extra:
        if n and n not in names and n not in OPP_LAST:
            names.append(n)
    return names + OPP_LAST


def write_results(rows):
    tmp = RESULT_CSV + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in CSV_FIELDS})
    os.replace(tmp, RESULT_CSV)


def add_result(result, started_at, ended_at, deck, video, kind=None, mode=None, turn=None, order=None, final=False):
    rows = read_results()
    if kind == "training":
        result = "none"  # トレモは勝ち負けを記録しない
    t = datetime.datetime.fromtimestamp(started_at)
    sec = max(0, int(ended_at - started_at))
    next_no = max([int(r["No"]) for r in rows if (r.get("No") or "").strip().isdigit()] + [last_no()]) + 1  # 消した番号は欠番
    rows.append({"No": str(next_no), "日付": t.strftime("%Y-%m-%d"), "時刻": t.strftime("%H:%M"),
                 "結果": RESULT_LABEL.get(result, "?"), "試合時間": f"{sec // 60}:{sec % 60:02d}",
                 "デッキ": deck or "", "動画": os.path.basename(video) if video else "",
                 "種類": EXTRA_KINDS.get(kind, "対戦"),
                 "モード": EXTRA_KINDS[kind] if kind in EXTRA_KINDS else MODE_LABEL.get(mode, "その他"),
                 "コイントス": TURN_LABEL.get(turn, ""), "先後": ORDER_LABEL.get(order, ""),
                 "決まり手": "ファイナルブロー" if final else "",
                 "記録時刻": datetime.datetime.fromtimestamp(ended_at).strftime("%Y-%m-%d %H:%M:%S")})
    write_results(rows)
    save_last_no(next_no)
    return rows


def update_last_mode(conf, video_path, mode):
    """録画のあとに見えたモードの合図で、直前の記録のモードを直す（動画の名前も）"""
    rows = read_results()
    if not rows or not video_path or rows[-1].get("動画") != os.path.basename(video_path):
        return None
    label = MODE_LABEL.get(mode, "その他")
    new_path = video_path
    stem, ext = os.path.splitext(video_path)
    for lab in MODE_LABEL.values():  # 前のタグをはずす
        if stem.endswith("_" + lab):
            stem = stem[: -len(lab) - 1]
    cand = f"{stem}_{label}{ext}"
    try:
        if os.path.exists(video_path) and not os.path.exists(cand):
            os.replace(video_path, cand)
            new_path = cand
    except Exception:
        log("動画の名前を変えられません: " + traceback.format_exc())
    if new_path != video_path:  # 最終盤面の画像も同じ名前に
        try:
            d_ = os.path.dirname(video_path)
            for fb_ in (False, True):
                ob, nb = board_path(d_, video_path, fb_), board_path(d_, new_path, fb_)
                if os.path.exists(ob) and not os.path.exists(nb):
                    os.replace(ob, nb)
        except Exception:
            log("最終盤面の画像の名前を変えられません: " + traceback.format_exc())
    rows[-1]["モード"] = label
    rows[-1]["動画"] = os.path.basename(new_path)
    write_results(rows)
    write_result_note(conf, rows)
    return new_path


BOARD_DIR = "最終盤面"  # 保存先の中に、試合の終わり5秒前の画面を画像で置く
BOARD_BEFORE_SEC = 9  # 動画の終わりの何秒前を最終盤面にするか
BOARD_FINAL_EXTRA = 20  # ファイナルブローで勝った試合は、さらにこれだけ前（攻撃の演出の前の盤面）


def board_path(save_dir, video_name, final=False):
    """動画に対応する最終盤面の画像の場所（ファイナルブローの試合は名前のうしろに _FB）"""
    return os.path.join(save_dir, BOARD_DIR, os.path.splitext(os.path.basename(video_name))[0] + ("_FB" if final else "") + ".jpg")


def make_board(save_dir, video_name, final=False):
    """動画の終わり9秒前（ファイナルブローで勝った試合は29秒前）を画像にする。できたら画像の場所、だめなら None"""
    if not video_name:
        return None
    video = os.path.join(save_dir, os.path.basename(video_name))
    out = board_path(save_dir, video_name, final)
    first = BOARD_BEFORE_SEC + (BOARD_FINAL_EXTRA if final else 0)
    mark = os.path.join(save_dir, BOARD_DIR, "_秒数.txt")  # 秒数を変えたら、前の秒数で作った画像は作り直す
    try:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        old = open(mark, encoding="utf-8").read().strip() if os.path.exists(mark) else ""
        cur_ = f"{BOARD_BEFORE_SEC}/{BOARD_FINAL_EXTRA}"
        if old != cur_:
            with open(mark, "w", encoding="utf-8") as f:
                f.write(cur_)
        if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(mark):
            return out
    except Exception:
        if os.path.exists(out):
            return out
    ff = find_ffmpeg()
    if not ff or not os.path.exists(video):
        return None
    try:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        for before in sorted({first, BOARD_BEFORE_SEC, 5, 2, 0.5}, reverse=True):  # 短すぎる動画のときは終わりに近いところで
            r = subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-sseof", f"-{before}", "-i", video,
                                "-frames:v", "1", "-q:v", "2", out],
                               capture_output=True, timeout=60, creationflags=NO_WINDOW)
            if r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 0:
                return out
    except Exception:
        log("最終盤面の画像を作れません: " + traceback.format_exc())
    return None


def set_fonts(root):
    """文字の形をそろえる（日本語を打ちこむときに、変換中の文字だけ形や大きさがちがって見えないように）"""
    try:
        import tkinter.font as tkfont
        fam = "Yu Gothic UI"
        if fam not in tkfont.families(root):
            fam = "Meiryo UI"
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont",
                     "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont"):
            try:
                tkfont.nametofont(name).configure(family=fam, size=10 if name != "TkSmallCaptionFont" else 9)
            except Exception:
                pass
        root.option_add("*TCombobox*Listbox.font", (fam, 10))  # 候補の一覧も同じ文字に
        root.option_add("*Entry.font", (fam, 10))
        root.option_add("*Spinbox.font", (fam, 10))
        ttk.Style(root).configure("TCombobox", padding=(4, 2))
    except Exception:
        pass

    def _unselect(e):  # 候補から選んだあと、文字が青く選ばれたまま残らないように
        w = e.widget
        def f():
            try:
                w.selection_clear()
                w.icursor("end")
            except Exception:
                pass
        root.after(1, f)
    root.bind_class("TCombobox", "<FocusOut>", _unselect, add="+")

    def _click_away(e):  # 入力欄の外をクリックしたら、入力欄からカーソルを外す（青い選択も消える）
        w = e.widget
        try:
            if isinstance(w, str) or "popdown" in str(w):
                return
            if w.winfo_class() in ("TCombobox", "TEntry", "Entry", "Spinbox", "TSpinbox", "Text", "Listbox", "Treeview"):
                return
            f = root.focus_get()
            if f is not None and f.winfo_class() in ("TCombobox", "TEntry", "Entry", "Spinbox", "TSpinbox"):
                w.winfo_toplevel().focus_set()
        except Exception:
            pass
    root.bind_all("<Button-1>", _click_away, add="+")
    if IS_WIN:  # 日本語の変換中の文字を、入力欄と同じ大きさにする
        for cls in ("TCombobox", "TEntry", "Entry", "Spinbox", "TSpinbox", "Text"):
            root.bind_class(cls, "<FocusIn>", lambda e: root.after(30, lambda w=e.widget: ime_font(w)), add="+")
            root.bind_class(cls, "<KeyPress>", lambda e: ime_font(e.widget), add="+")


class _LOGFONTW(ctypes.Structure):
    _fields_ = [("lfHeight", ctypes.c_long), ("lfWidth", ctypes.c_long), ("lfEscapement", ctypes.c_long),
                ("lfOrientation", ctypes.c_long), ("lfWeight", ctypes.c_long), ("lfItalic", ctypes.c_byte),
                ("lfUnderline", ctypes.c_byte), ("lfStrikeOut", ctypes.c_byte), ("lfCharSet", ctypes.c_byte),
                ("lfOutPrecision", ctypes.c_byte), ("lfClipPrecision", ctypes.c_byte), ("lfQuality", ctypes.c_byte),
                ("lfPitchAndFamily", ctypes.c_byte), ("lfFaceName", ctypes.c_wchar * 32)]


def ime_font(widget):
    """変換中の文字（IME）のフォントを、その入力欄の文字と同じにする"""
    try:
        import tkinter.font as tkfont
        hwnd = ctypes.windll.user32.GetFocus()
        if not hwnd:
            return
        try:
            f = tkfont.Font(root=widget, font=widget.cget("font") or "TkTextFont")
        except Exception:
            f = tkfont.nametofont("TkTextFont")
        a = f.actual()
        size = abs(int(a.get("size", 10))) or 10
        px = int(round(size * widget.winfo_fpixels("1i") / 72.0))  # ポイント → 画面の点の数
        lf = _LOGFONTW()
        lf.lfHeight = -px
        lf.lfWeight = 400
        lf.lfCharSet = 1  # DEFAULT_CHARSET
        lf.lfQuality = 5  # CLEARTYPE_QUALITY
        lf.lfFaceName = (a.get("family") or "Yu Gothic UI")[:31]
        imm = ctypes.windll.imm32
        imm.ImmGetContext.restype = ctypes.c_void_p
        himc = imm.ImmGetContext(ctypes.c_void_p(hwnd))
        if himc:
            imm.ImmSetCompositionFontW(ctypes.c_void_p(himc), ctypes.byref(lf))
            imm.ImmReleaseContext(ctypes.c_void_p(hwnd), ctypes.c_void_p(himc))
    except Exception:
        pass


def row_key(r):
    """戦績の1試合を見分ける印（通し番号。動画を消したり名前が変わったりしても変わらない）"""
    no = (r.get("No") or "").strip()
    if no:
        return ("No", no)
    return (r.get("記録時刻", ""), r.get("日付", ""), r.get("時刻", ""))


def find_row(rows, key):
    """印に合う試合（なければ None）"""
    for r in reversed(rows):
        if row_key(r) == key:
            return r
    return None


def focused_widget(w):
    """今フォーカスのある部品（選ぶ欄の一覧が開いているときなどは tkinter がエラーを出すので None）"""
    try:
        return w.focus_get()
    except Exception:
        return None


def enforce_video_limit(conf, keep=None):
    """保存先の動画の合計が上限をこえたら、古い動画から消して上限の8割までへらす（＝上限の5分の1をあける）。
    消すのはこのソフトが作った動画（MD_～.mp4）だけ。いちばん新しい動画（keep）は消さない。消した名前を返す"""
    try:
        limit = float(conf.get("max_gb") or 0)
    except (TypeError, ValueError):
        limit = 0
    if limit <= 0:
        return []
    d = conf.get("save_dir", "")
    vids = []
    for p in glob.glob(os.path.join(d, "MD_*.mp4")):
        try:
            vids.append((os.path.getmtime(p), os.path.getsize(p), p))
        except OSError:
            pass
    total = sum(v[1] for v in vids)
    cap = limit * 1024 ** 3
    if total <= cap:
        return []
    target = cap * 0.8
    removed = []
    for mt, sz, p in sorted(vids):  # 古い順
        if total <= target:
            break
        if keep and os.path.abspath(p) == os.path.abspath(keep):
            continue
        try:
            os.remove(p)
            total -= sz
            removed.append(os.path.basename(p))
            for fb_ in (False, True):  # 最終盤面の画像も消す
                bp = board_path(d, p, fb_)
                if os.path.exists(bp):
                    os.remove(bp)
        except OSError:
            log("動画を消せませんでした: " + p)
    if removed:
        log(f"保存先が上限（{limit:g}GB）をこえたので、古い動画を{len(removed)}本消しました: " + "、".join(removed))
        try:  # 戦績の「動画」の欄も空に
            rows = read_results()
            gone = set(removed)
            ch = False
            for r in rows:
                if r.get("動画") in gone:
                    r["動画"] = ""
                    ch = True
            if ch:
                write_results(rows)
        except Exception:
            log("戦績の動画の欄を直せません: " + traceback.format_exc())
    return removed


_memo_wins = {}  # 試合ごとに開いているメモの窓（1試合に1つ）


CUR_MEMO = "今の試合"  # 試合中に書く「今の試合のメモ」の印（試合が終わったら、その試合のメモになる）


def open_memo_window(parent, app, key):
    """試合のメモを書く窓（新しいページ）。1試合に1メモ。key が CUR_MEMO なら今の試合のメモ"""
    old = _memo_wins.get(key)
    if old is not None:
        try:
            if old.winfo_exists():  # もう開いていたら、それを前に出す
                old.deiconify()
                old.lift()
                old.focus_force()
                return
        except Exception:
            pass
    if key == CUR_MEMO:
        r_ = None
        text0 = getattr(app, "cur_memo", "")
    else:
        r_ = find_row(read_results(), key)
        if r_ is None:
            messagebox.showinfo(APP_NAME, "その試合が見つかりません。", parent=parent)
            return
        text0 = r_.get("メモ") or ""
    w = tk.Toplevel(parent)
    w.memo_key = key
    _memo_wins[key] = w
    w.bind("<Destroy>", lambda e: _memo_wins.pop(w.memo_key, None) if e.widget is w else None, add="+")
    w.title("📝 試合のメモ")
    w.geometry("520x380")
    w.head = tk.Label(w, text="", anchor="w", font=("Yu Gothic UI", 10, "bold"))
    w.head.pack(fill="x", padx=12, pady=(10, 4))

    def set_head(row):
        if row is None:
            w.head.config(text="🔴 今の試合のメモ（試合が終わったら、その試合に記録します）", fg="#c05000")
        else:
            w.head.config(fg="black", text=(
                f"{no_text(row)}　{row.get('日付', '')[5:].replace('-', '/')} {row.get('時刻', '')}　{mode_mark(row)}　{result_mark(row)}"
                + (f"　🃏 {row.get('デッキ')}" if row.get("デッキ") else "")
                + (f"　🆚 {row.get('相手デッキ')}" if row.get("相手デッキ") else "")))
    w.set_head = set_head
    set_head(r_)
    fr = tk.Frame(w)
    fr.pack(fill="both", expand=True, padx=12)
    txt = tk.Text(fr, wrap="word", font=("Yu Gothic UI", 11), undo=True)
    w.txt = txt
    sb = ttk.Scrollbar(fr, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    txt.pack(side="left", fill="both", expand=True)
    txt.insert("1.0", text0)
    txt.edit_modified(False)  # 書きかえたときだけ、×で閉じたときに保存する
    txt.focus_set()
    txt.mark_set("insert", "end-1c")

    def save(close=True):
        memo = txt.get("1.0", "end-1c").strip()
        if w.memo_key == CUR_MEMO:  # 今の試合：試合が終わったときに記録する
            app.cur_memo = memo
        else:
            rows2 = read_results()
            t = find_row(rows2, w.memo_key)
            if t is None:
                messagebox.showinfo(APP_NAME, "その試合が見つかりません（消されたかもしれません）。", parent=w)
                return
            t["メモ"] = memo
            write_results(rows2)
            write_result_note(app.conf, rows2)
            try:
                app.refresh_stats()
                rw = getattr(app, "results_win", None)
                if rw is not None and rw.winfo_exists():
                    rw.refresh()
            except Exception:
                pass
        txt.edit_modified(False)
        if close:
            w.destroy()

    w.save = save
    b = tk.Frame(w)
    b.pack(fill="x", padx=12, pady=8)
    tk.Button(b, text="保存して閉じる", command=save, width=14).pack(side="right")
    tk.Button(b, text="閉じる（保存しない）", command=w.destroy).pack(side="right", padx=6)
    tk.Label(b, text="Ctrl+S で保存", fg="#888").pack(side="left")
    w.bind("<Control-s>", lambda e: save(close=False))
    w.protocol("WM_DELETE_WINDOW", lambda: (save() if txt.edit_modified() else w.destroy()))
    w.lift()


def attach_cur_memo(app, row):
    """試合が終わった：今の試合のメモをその試合に書いて、開いているメモの窓もその試合のものにする"""
    memo = getattr(app, "cur_memo", "")
    w = _memo_wins.get(CUR_MEMO)
    try:
        if w is not None and w.winfo_exists():
            memo = w.txt.get("1.0", "end-1c").strip()  # 書きかけ（保存前）もふくめる
            _memo_wins.pop(CUR_MEMO, None)
            w.memo_key = row_key(row)
            _memo_wins[w.memo_key] = w
            w.set_head(row)
            w.txt.edit_modified(bool(memo))
        else:
            w = None
    except Exception:
        w = None
    app.cur_memo = ""
    return memo


def show_board_window(parent, conf, r_):
    """試合の最終盤面（動画の終わり5秒前）を窓に出す"""
    name = r_.get("動画", "")
    if not name:
        messagebox.showinfo(APP_NAME, "この試合には動画がないので、最終盤面を出せません。\n（「録画しない」で記録した試合など）", parent=parent)
        return
    img_path = make_board(conf.get("save_dir", ""), name, is_final_win(r_))
    if not img_path:
        messagebox.showinfo(APP_NAME, "最終盤面の画像を作れませんでした（動画が見つからないか、ffmpeg が使えません）。", parent=parent)
        return
    try:
        im = Image.open(img_path)
        im.thumbnail((int(parent.winfo_screenwidth() * 0.8), int(parent.winfo_screenheight() * 0.8)))
    except Exception:
        log("最終盤面を開けません: " + traceback.format_exc())
        if IS_WIN:
            os.startfile(img_path)
        return
    w = tk.Toplevel(parent)
    w.title(f"最終盤面　{no_text(r_)}　{r_.get('日付', '')[5:].replace('-', '/')} {r_.get('時刻', '')}　{result_mark(r_)}"
            + (f"　🆚 {r_.get('相手デッキ')}" if r_.get("相手デッキ") else ""))
    w._img = ImageTk.PhotoImage(im)
    tk.Label(w, image=w._img).pack()
    b = tk.Frame(w)
    b.pack(fill="x", padx=8, pady=6)
    sec_ = BOARD_BEFORE_SEC + (BOARD_FINAL_EXTRA if is_final_win(r_) else 0)
    tk.Label(b, text=f"動画の終わり{sec_}秒前の画面" + ("（⚔ ファイナルブローで勝ったので、攻撃の前）" if is_final_win(r_) else ""),
             fg="#666").pack(side="left")
    tk.Button(b, text="閉じる", command=w.destroy).pack(side="right")
    tk.Button(b, text="画像のフォルダを開く",
              command=lambda: os.startfile(os.path.dirname(img_path)) if IS_WIN else None).pack(side="right", padx=6)
    w.bind("<Escape>", lambda e: w.destroy())
    w.lift()
    w.focus_force()


def tally(rows):
    rows = [r for r in rows if not is_replay(r)]  # リプレイは勝率に数えない
    w = sum(1 for r in rows if r.get("結果") == "勝ち")
    l = sum(1 for r in rows if r.get("結果") == "負け")
    d = sum(1 for r in rows if r.get("結果") == "引き分け")
    rate = f"{w / (w + l) * 100:.0f}%" if (w + l) else "-"
    return w, l, d, rate


def ht_tags(r):
    """その試合の誘発タグ（前の名前は今の名前にそろえる。「なし」はふくめない）"""
    return [HT_OLD.get(t, t) for t in (r.get("誘発") or "").split("・") if t and t != HT_NONE]


def ht_recorded(r):
    """誘発を記録した試合か（誘発をつけた or 「なし」を押した）。空は記録していない（記録忘れ）"""
    return bool((r.get("誘発") or "").strip())


def ht_toggle_list(tags, name):
    """誘発タグをつける／はずす。「なし」を押すとほかは消え、ほかを押すと「なし」は消える"""
    tags = list(tags)
    if name in tags:
        tags.remove(name)
    elif name == HT_NONE:
        tags = [HT_NONE]
    else:
        tags = [t for t in tags if t != HT_NONE] + [name]
    order = HANDTRAPS + [HT_NONE]
    tags.sort(key=lambda t: order.index(t) if t in order else 99)
    return tags


def tally_text(rows):
    w, l, d, rate = tally(rows)
    return f"{w}勝{l}敗" + (f"{d}分" if d else "") + f"（勝率 {rate}）"


def write_result_note(conf, rows):
    """Obsidian 用の戦績ノートを作り直す（中身は CSV から毎回作る）"""
    path = conf.get("result_note")
    if not path:
        return
    rows = [r for r in rows if not is_archived(r)]  # アーカイブした試合はノートに出さない
    today = datetime.date.today().strftime("%Y-%m-%d")
    lines = ["---", "tags: [マスターデュエル, 戦績]", "---", "", "# マスターデュエル戦績", "",
             "> MD録画が試合のたびに自動で作り直すノート。直すときは MD録画の「直前の結果を直す」か、"
             f"`{os.path.basename(RESULT_CSV)}` を直す（このノートを直接書きかえても次の試合で消える）", "",
             "## まとめ", "",
             f"- **今日**：{tally_text([r for r in rows if r.get('日付') == today])}",
             f"- **直近20戦**：{tally_text(rows[-20:])}",
             f"- **通算**：{tally_text(rows)}（{sum(1 for r in rows if not is_replay(r))}試合）",
             f"- **リプレイ**：{sum(1 for r in rows if kind_of(r) == 'リプレイ')}本／"
             f"**トレーニング**：{sum(1 for r in rows if kind_of(r) == 'トレーニング')}回（勝率には数えない）", ""]
    decks = {}
    for r in rows:
        if is_replay(r):
            continue
        decks.setdefault(r.get("デッキ") or "（なし）", []).append(r)
    if len(decks) > 1 or (decks and "（なし）" not in decks):
        lines += ["## デッキ別", "", "| デッキ | 成績 | 試合数 |", "|---|---|---|"]
        for k, v in sorted(decks.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"| {k} | {tally_text(v)} | {len(v)} |")
        lines.append("")
    opps = {}
    for r in rows:
        if not is_replay(r) and (r.get("相手デッキ") or "").strip():
            opps.setdefault(r.get("相手デッキ").strip(), []).append(r)
    if opps:
        lines += ["## 相手のデッキ別", "", "| 相手のデッキ | 成績 | 試合数 |", "|---|---|---|"]
        for k, v in sorted(opps.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"| {k} | {tally_text(v)} | {len(v)} |")
        lines.append("")
    modes = {}
    for r in rows:
        if not is_replay(r):
            modes.setdefault(mode_of(r), []).append(r)
    if modes:
        lines += ["## モード別", "", "| モード | 成績 | 試合数 |", "|---|---|---|"]
        for k in ("ランク", "DC", "イベント", "ルームマッチ", "その他"):
            if k in modes:
                lines.append(f"| {MODE_ICON[k]} {k} | {tally_text(modes[k])} | {len(modes[k])} |")
        lines.append("")
    turns = {}
    for r in rows:
        if not is_replay(r) and turn_of(r):
            turns.setdefault(turn_of(r), []).append(r)
    if turns:
        lines += ["## コイントス別", "", "| コイントス | 成績 | 試合数 |", "|---|---|---|"]
        for k in ("勝ち", "負け"):
            if k in turns:
                lines.append(f"| 🪙 {k} | {tally_text(turns[k])} | {len(turns[k])} |")
        lines.append("")
    ords = {}
    for r in rows:
        if not is_replay(r) and order_of(r):
            ords.setdefault(order_of(r), []).append(r)
    if ords:
        lines += ["## 先攻・後攻別", "", "| 先後 | 成績 | 試合数 |", "|---|---|---|"]
        for k in ("先攻", "後攻"):
            if k in ords:
                lines.append(f"| {k} | {tally_text(ords[k])} | {len(ords[k])} |")
        lines.append("")
    days = {}
    for r in rows:
        days.setdefault(r.get("日付", ""), []).append(r)
    lines += ["## 日ごと", "", "| 日付 | 成績 |", "|---|---|"]
    for k in sorted(days, reverse=True)[:30]:
        lines.append(f"| {k} | {tally_text(days[k])} |")
    lines += ["", "## 試合の記録（新しい順）", "", "| No. | 日付 | 時刻 | モード | コイン | 先後 | 結果 | 試合時間 | デッキ | 相手 | メモ | 動画 |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in reversed(rows[-300:]):
        mark = result_mark(r)
        lines.append(f"| {no_text(r)} | {r.get('日付', '')} | {r.get('時刻', '')} | {mode_mark(r)} | {coin_mark(r)} | {order_of(r)} | {mark} | {r.get('試合時間', '')} | "
                     f"{r.get('デッキ', '')} | {r.get('相手デッキ', '')} | {' '.join((r.get('メモ') or '').split()).replace('|', '／')} | {r.get('動画', '')} |")
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, path)
    except Exception:
        log("戦績ノートを書けません: " + traceback.format_exc())


# ------------------------------------------------------------ 録画
class Recorder:
    def __init__(self, conf, ffmpeg, encoder):
        self.conf = conf
        self.ffmpeg = ffmpeg
        self.encoder = encoder
        self.proc = None
        self.audio_thread = None
        self.audio_stop = threading.Event()
        self.audio_ok = False
        self.audio_err = ""
        self.audio_t0 = None
        self.video_t0 = None
        self.err_tail = b""
        self.started_at = None
        self.save_dir_changed = None

    # ---- 音（PCの音をそのまま録る：WASAPI ループバック）
    def _audio_loop(self, path):
        try:
            if IS_WIN:
                try:
                    ctypes.windll.ole32.CoInitializeEx(None, 0)
                except Exception:
                    pass
            import soundcard as sc
            sr = 48000
            spk = sc.default_speaker()
            mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
            wf = wave.open(path, "wb")
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            written = 0
            with mic.recorder(samplerate=sr, channels=2) as rec:
                self.audio_t0 = time.perf_counter()
                while not self.audio_stop.is_set():
                    data = rec.record(numframes=sr // 20)
                    now = time.perf_counter()
                    if data.ndim == 1:
                        data = np.stack([data, data], axis=1)
                    data = data[:, :2]
                    # 無音のあいだ音が来ないことがあるので、そのぶん無音で埋めて時間を合わせる
                    expected = int((now - self.audio_t0) * sr)
                    gap = expected - (written + len(data))
                    if gap > sr // 10:
                        wf.writeframes(np.zeros((gap, 2), dtype=np.int16).tobytes())
                        written += gap
                    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype(np.int16)
                    wf.writeframes(pcm.tobytes())
                    written += len(pcm)
            wf.close()
            self.audio_ok = written > sr // 2
        except Exception as e:
            self.audio_err = f"{type(e).__name__}: {e}"
            log("音の録音エラー: " + traceback.format_exc())
            self.audio_ok = False

    def _stderr_loop(self, proc):
        try:
            while True:
                chunk = proc.stderr.read1(4096) if hasattr(proc.stderr, "read1") else proc.stderr.read(256)
                if not chunk:
                    break
                if self.video_t0 is None and b"Output #0" in (self.err_tail + chunk):
                    self.video_t0 = time.perf_counter()
                self.err_tail = (self.err_tail + chunk)[-6000:]
        except Exception:
            pass

    def _video_cmd(self, crect, method, hwnd=None):
        fps = int(self.conf["fps"])
        base = [self.ffmpeg, "-hide_banner", "-y"]
        if method == "window":
            src = (f"gfxcapture=hwnd={int(hwnd)}:max_framerate={fps}:capture_cursor=0:width=-2:height=-2,"
                   f"hwdownload,format=bgra,fps={fps},format=yuv420p")
            return base + ["-filter_complex", src] + encoder_args(self.encoder, fps) + ["-an", self.tmp_video]
        x, y, w, h = clip_to_screens(crect)
        w -= w % 2
        h -= h % 2
        if method == "ddagrab":
            mons = monitor_list()
            idx, ox, oy = 0, x, y
            for i, m in enumerate(mons):
                if m[0] <= x + w // 2 < m[2] and m[1] <= y + h // 2 < m[3]:
                    idx, ox, oy = i, x - m[0], y - m[1]
                    break
            src = f"ddagrab=output_idx={idx}:framerate={fps}:draw_mouse=0:offset_x={max(0, ox)}:offset_y={max(0, oy)}:video_size={w}x{h}"
            cmd = base + ["-f", "lavfi", "-i", src, "-vf", "hwdownload,format=bgra,format=yuv420p"]
        else:
            cmd = base + ["-f", "gdigrab", "-framerate", str(fps), "-draw_mouse", "0",
                          "-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}",
                          "-i", "desktop", "-vf", "format=yuv420p"]
        return cmd + encoder_args(self.encoder, fps) + ["-an", self.tmp_video]

    def start(self, crect, hwnd=None):
        try:
            os.makedirs(self.conf["save_dir"], exist_ok=True)
        except Exception:
            # 保存先が作れない（ドライブがない など）→ ビデオフォルダの中に作って保存する
            bad = self.conf["save_dir"]
            self.conf["save_dir"] = default_save_dir()
            os.makedirs(self.conf["save_dir"], exist_ok=True)
            self.save_dir_changed = (bad, self.conf["save_dir"])
            log(f"保存先「{bad}」が作れなかったので、「{self.conf['save_dir']}」に保存します")
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self.final = os.path.join(self.conf["save_dir"], f"MD_{stamp}.mp4")
        self.tmp_video = os.path.join(self.conf["save_dir"], f"MD_{stamp}.rec.mkv")
        self.tmp_audio = os.path.join(self.conf["save_dir"], f"MD_{stamp}.rec.wav")
        self.started_at = time.time()

        if self.conf.get("audio", True):
            self.audio_stop.clear()
            self.audio_thread = threading.Thread(target=self._audio_loop, args=(self.tmp_audio,), daemon=True)
            self.audio_thread.start()

        methods = [self.conf.get("capture", "window")]
        if methods[0] == "window" and not hwnd:
            methods = []
        if "gdigrab" not in methods:
            methods.append("gdigrab")
        for m in methods:
            self.video_t0 = None
            self.err_tail = b""
            if m != "window" and not crect:
                continue
            cmd = self._video_cmd(crect, m, hwnd)
            log("録画開始: " + " ".join(cmd))
            launch = time.perf_counter()
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.PIPE, creationflags=NO_WINDOW)
            threading.Thread(target=self._stderr_loop, args=(self.proc,), daemon=True).start()
            # すぐ落ちたら次の方式で
            for _ in range(25):
                if self.proc.poll() is not None:
                    break
                time.sleep(0.1)
            if self.proc.poll() is None:
                if self.video_t0 is None:
                    self.video_t0 = launch + 0.5
                self.method = m
                return True
            log(f"録画の起動に失敗({m}): " + self.err_tail.decode("utf-8", "replace")[-1500:])
        self.audio_stop.set()
        return False

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self, tag=None):
        """止めて mp4 にする。保存したパスを返す。tag があればファイル名の最後につける"""
        if tag:
            self.final = self.final[:-4] + f"_{tag}.mp4"
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.stdin.write(b"q")
                    self.proc.stdin.flush()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=20)
            except Exception:
                self.proc.kill()
        self.audio_stop.set()
        if self.audio_thread:
            self.audio_thread.join(timeout=5)

        if not os.path.exists(self.tmp_video) or os.path.getsize(self.tmp_video) < 1000:
            log("録画ファイルができていません: " + self.err_tail.decode("utf-8", "replace")[-1500:])
            return None

        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", self.tmp_video]
        use_audio = self.audio_ok and os.path.exists(self.tmp_audio)
        if use_audio:
            off = 0.0
            if self.audio_t0 is not None and self.video_t0 is not None:
                off = self.video_t0 - self.audio_t0
            off += float(self.conf.get("audio_offset", 0.0))
            if off >= 0:
                cmd += ["-ss", f"{off:.3f}", "-i", self.tmp_audio]
            else:
                cmd += ["-itsoffset", f"{-off:.3f}", "-i", self.tmp_audio]
            cmd += ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
        else:
            cmd += ["-map", "0:v", "-c:v", "copy"]
        cmd += ["-movflags", "+faststart", self.final]
        r = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW)
        if r.returncode == 0 and os.path.exists(self.final):
            for p in (self.tmp_video, self.tmp_audio):
                try:
                    os.remove(p)
                except Exception:
                    pass
            return self.final
        log("mp4にできませんでした: " + r.stderr.decode("utf-8", "replace")[-1500:])
        keep = self.final[:-4] + ".mkv"
        try:
            os.replace(self.tmp_video, keep)
            return keep
        except Exception:
            return self.tmp_video


class NullRecorder:
    """「録画しない」のとき：動画は録らずに、試合の始まりと終わりだけ数える"""
    novideo = True

    def __init__(self, *a):
        self.audio_ok = True
        self.audio_err = ""
        self.started_at = None
        self.save_dir_changed = None

    def start(self, crect, hwnd=None):
        self.started_at = time.time()
        log("録画しない設定なので、動画は録らずに戦績だけ記録します")
        return True

    def alive(self):
        return True

    def stop(self, tag=None):
        return None


# ------------------------------------------------------------ 見張り（裏で動く）
class Watcher(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.cmds = queue.Queue()
        self.quit = threading.Event()

    def send(self, *msg):
        self.app.inbox.put(msg)

    def run(self):
        try:
            self._run()
        except Exception:
            log("見張りが止まりました: " + traceback.format_exc())
            self.send("status", "エラーで止まりました（md_recorder_log.txt を見てください）", "err")

    def _run(self):
        conf = self.app.conf
        log(f"見張りを始めました（版 {APP_VERSION}）")
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            self.send("status", "ffmpeg が見つかりません。入れたばかりならパソコンを再起動してください（入っていなければ MD録画.bat を開き直すと入ります）", "err")
            return
        if not conf.get("encoder"):
            self.send("status", "準備中（録画の方式を調べています）…", "info")
            conf["encoder"] = pick_encoder(ffmpeg)
            self.app.inbox.put(("save_conf",))
        templates = load_templates(conf)
        sct = mss.mss()

        pid = None
        hwnd = None
        crect = None
        last_scan = 0.0
        last_win = 0.0
        rec = None
        rec_manual = False
        end_at = None
        end_wait = False
        start_hits = 0
        armed = True
        cooldown_until = 0.0
        last_ui = 0.0
        peak_ss = 0.0
        last_near_log = 0.0
        rec_start_armed = False  # 録画中、開始の合図がいったん消えたか
        rec_start_hits = 0
        end_best = [0.0, None, None]  # 終わりの合図のいちばん高い似かた、その勝敗、リプレイ／トレーニングだったか
        near_best = [0.0, None]       # きびしさに少し届かなかった勝ち負けの合図（いちばん高い似かた、その勝敗）
        cur_mode_name = [None]    # 覚えているモードの合図の名前（「イベント」のときは今のモードの欄にイベントと出す）
        cur_mode = [None]         # 覚えているモード（最後に通ったモードの画面）。別のモードの画面を通るまで続く
        turn_seen = [None, 0.0]   # 最後に見たコイントスの合図と、その時刻
        rec_turn = [None]         # この録画のコイントス
        rec_final = [False]       # この録画でファイナルブローの合図を見たか
        last_final_check = [0.0]

        def check_final(img, now_):
            """ファイナルブローの合図を見る（0.15秒に1回）"""
            if img is None or now_ - last_final_check[0] < 0.15:
                return False
            last_final_check[0] = now_
            for t in templates:
                if t.kind != "final":
                    continue
                try:
                    sc_ = t.score(img)
                except Exception:
                    continue
                if sc_ >= conf["threshold"]:
                    log(f"ファイナルブローの合図を見つけた ({sc_:.2f})")
                    return True
            return False
        last_turn_check = [0.0]
        last_stop = [0.0]         # 前の録画が終わった時刻（それより前に見たコイントスは次の試合に使わない）
        coin_manual = [None]      # 手で選んだコイントス（次の録画に使う）
        order_seen = [None, 0.0]  # 先攻・後攻（いちばんはっきり当たったほう）と、その時刻
        order_best = {}           # 前の試合のあと、先攻・後攻それぞれのいちばん高い似かた
        rec_order = [None]        # この録画の先攻・後攻
        order_manual = [None]     # 手で選んだ先攻・後攻（次の録画に使う）
        last_order_check = [0.0]
        last_order_log = [0.0]

        def check_order(img, now_):
            """先攻・後攻の合図を見る（0.2秒に1回）。見つけたら first / second を返す"""
            if img is None or now_ - last_order_check[0] < 0.2:
                return None
            last_order_check[0] = now_
            # 「あなたが先攻です」「あなたが後攻です」は1文字しかちがわないので、
            # どの合図もぜんぶの合図の場所で比べて、いちばん似ているほうを選ぶ
            ots = [t for t in templates if t.kind == "order"]
            per = {}
            loc = (0.0, None)  # 文がいちばん似ていた場所
            for t in ots:
                sc_ = 0.0
                for u in ots:
                    try:
                        v_ = t.score_at(img, u.rect)
                    except Exception:
                        continue
                    sc_ = max(sc_, v_)
                    if v_ > loc[0]:
                        loc = (v_, u.rect)
                per[t.result] = max(per.get(t.result, 0.0), sc_)
            best, found = 0.0, None
            if per and loc[1] is not None and loc[0] >= conf["threshold"] - 0.1:
                # 「あなたが○攻です」が出ている：黄色い文字の形で先攻か後攻かを決める
                # （DCとトレモで帯の見た目がちがっても、文字の形は同じなので見分けられる）
                W_, H_ = img.size
                x0, y0, x1, y1 = loc[1]
                pad = 0.03
                crop = img.crop((max(0, int((x0 - pad) * W_)), max(0, int((y0 - pad) * H_)),
                                 min(W_, int((x1 + pad) * W_)), min(H_, int((y1 + pad) * H_))))
                ys_ = yellow_sig(crop)
                yper = {}
                if ys_ is not None:
                    for t in ots:
                        if t.ysig is not None:
                            yper[t.result] = max(yper.get(t.result, -1.0), float((ys_ * t.ysig).sum()))
                yr = sorted(yper.items(), key=lambda kv: -kv[1])
                if now_ - last_order_log[0] > 0.5:
                    last_order_log[0] = now_  # 調べるための記録（0.5秒に1回まで）
                    log("　先攻・後攻の似かた：" + "・".join(f"{ORDER_LABEL.get(k_, k_)}{v_:.2f}" for k_, v_ in per.items())
                        + "　黄色い文字：" + ("・".join(f"{ORDER_LABEL.get(k_, k_)}{v_:.2f}" for k_, v_ in yper.items()) or "なし"))
                if yr and yr[0][1] >= YELLOW_MIN and yr[0][1] - (yr[1][1] if len(yr) > 1 else 0.0) >= YELLOW_MARGIN:
                    if order_seen[1] <= last_stop[0]:
                        order_best.clear()
                    order_best[yr[0][0]] = max(order_best.get(yr[0][0], 0.0), yr[0][1])
                    found = max(order_best.items(), key=lambda kv: kv[1])[0]
                    best = order_best[found]
            if found:
                if order_seen[0] != found or now_ - order_seen[1] > 10:
                    sc_txt = "・".join(f"{ORDER_LABEL.get(k_, k_)}{v_:.2f}" for k_, v_ in per.items())
                    log(f"先攻・後攻の合図を見つけた ({best:.2f}, {ORDER_LABEL.get(found)})　この画面の似かた：{sc_txt}")
                if order_seen[0] != found or order_seen[1] <= last_stop[0]:
                    self.send("order", found)
                order_seen[0], order_seen[1] = found, now_
                order_manual[0] = None
            return found
        kind_from_start = [False]  # リプレイ／トレーニングが開始の合図で決まったか
        replay_seen = [0.0]        # 「リプレイ／トレモだと分かる画面」を最後に見た時刻（録画は始めない）
        hint_kind = [None]         # その画面が replay か training か
        manual_kind = [None]       # 手で選んだ「リプレイ」「トレーニング」（次の録画に使う）
        last_hint_check = [0.0]

        def remember():
            """開き直しても引きつげるように、覚えたモードとリプレイ／トレモの画面を保存する"""
            conf["memo"] = {"mode": cur_mode[0], "mode_name": cur_mode_name[0], "hint": hint_kind[0], "hint_at": replay_seen[0],
                            "stop_at": last_stop[0], "saved_at": time.time()}
            self.app.inbox.put(("save_conf",))

        # 前に動いていたときの記憶を引きつぐ（30分以内なら）
        memo = conf.get("memo") or {}
        if time.time() - float(memo.get("saved_at", 0)) < 30 * 60:
            if memo.get("mode") in MODE_LABEL:
                cur_mode[0] = memo["mode"]
                cur_mode_name[0] = memo.get("mode_name")
                self.send("mode", cur_mode[0], cur_mode_name[0])
            if memo.get("hint") in EXTRA_KINDS and float(memo.get("hint_at", 0)) > float(memo.get("stop_at", 0)):
                hint_kind[0] = memo["hint"]
                replay_seen[0] = float(memo["hint_at"])
                self.send("mode", hint_kind[0])
            log(f"前の記憶を引きつぎました（モード：{MODE_LABEL.get(cur_mode[0], 'なし')}"
                f"{'・次は' + EXTRA_KINDS[hint_kind[0]] if hint_kind[0] and replay_seen[0] else ''}）")

        def kind_allowed(k):
            """この種類（replay / training）を録画するか"""
            if k == "replay":
                return bool(conf.get("rec_replay", True))
            if k == "training":
                return bool(conf.get("rec_training", True))
            return True

        skipping = [None, 0.0]  # 録画しない種類の試合が終わるのを待っている（種類, 始まった時刻）

        def is_replay_hint(t):
            """リプレイ再生開始・トレーニング開始の合図：録画は始めず、種類を覚えるだけ"""
            return t.kind == "start" and t.result in EXTRA_KINDS

        def check_replay_hint(img, now_):
            """リプレイ／トレモだと分かる画面を見る（0.1秒に1回）。見たらその種類を返す"""
            if img is None or now_ - last_hint_check[0] < 0.1:
                return None
            last_hint_check[0] = now_
            best, found = 0.0, None
            for t in templates:
                if not is_replay_hint(t):
                    continue
                try:
                    sc_ = t.score(img)
                except Exception:
                    continue
                if sc_ >= conf["threshold"] and sc_ > best:
                    best, found = sc_, t.result
            if found:
                if replay_seen[0] <= last_stop[0] or hint_kind[0] != found:
                    log(f"{EXTRA_KINDS[found]}だと分かる画面を見ました ({best:.2f})。次の録画は{EXTRA_KINDS[found]}にします")
                    self.send("mode", found)  # 今のモードの欄に出す
                replay_seen[0] = now_
                hint_kind[0] = found
                remember()
            return found
        kind_score = [0.0]         # 終わりの合図でリプレイ／トレーニングを決めたときの似かた
        last_kind_near = [0.0]

        def check_turn(img, now_):
            """コイントスの合図を見る（0.3秒に1回）。見つけたら win / lose を返す"""
            if img is None or now_ - last_turn_check[0] < 0.3:
                return None
            last_turn_check[0] = now_
            best, found = 0.0, None
            for t in templates:
                if t.kind != "turn":
                    continue
                try:
                    sc_ = t.score(img)
                except Exception:
                    continue
                if sc_ >= conf["threshold"] and sc_ > best:
                    best, found = sc_, t.result
            if found:
                if turn_seen[0] != found or now_ - turn_seen[1] > 10:
                    log(f"コイントスの合図を見つけた ({best:.2f}, コイントス{TURN_LABEL.get(found)})")
                if turn_seen[0] != found or turn_seen[1] <= last_stop[0]:
                    self.send("coin", found)
                turn_seen[0], turn_seen[1] = found, now_
                coin_manual[0] = None
            return found
        rec_mode = [None]         # この録画のモード
        last_mode_check = [0.0]

        def check_mode(img, now_):
            """モードの合図を見る（0.4秒に1回）。見つけたらそのモードを返す"""
            if img is None or now_ - last_mode_check[0] < 0.4:
                return None
            last_mode_check[0] = now_
            best, found, fname = 0.0, None, None
            dc_hit = None  # DCの合図も見えたか（イベントの「カップ」はデュエリストカップにも当たるので、DCを先にする）
            for t in templates:
                if t.kind != "mode":
                    continue
                try:
                    sc_ = t.score(img)
                except Exception:
                    continue
                if sc_ >= conf["threshold"]:
                    if t.result == "dc" and (dc_hit is None or sc_ > dc_hit[0]):
                        dc_hit = (sc_, t.name)
                    if sc_ > best:
                        best, found, fname = sc_, t.result, t.name
            if dc_hit and found != "dc":
                if found == "event" and now_ - getattr(check_mode, "_last_pri_log", 0) > 10:
                    log(f"イベントとDCの両方の合図が見えたので、DC（デュエリストカップ）にしました ({dc_hit[0]:.2f})")
                    check_mode._last_pri_log = now_
                best, found, fname = dc_hit[0], "dc", dc_hit[1]
            if found and (cur_mode[0] != found or cur_mode_name[0] != fname):
                if cur_mode[0] != found:
                    log(f"モードの画面を通ったので「{MODE_LABEL.get(found)}」を覚えました ({best:.2f}・{fname})")
                cur_mode[0] = found
                cur_mode_name[0] = fname
                self.send("mode", found, fname)
                remember()
            return found

        def deck_for(mode_):
            """この試合のデッキ：ランクならランク用、DCならDC用、ほかは覚えているモードのほう（なければランク用）"""
            m_ = mode_ if mode_ in ("rank", "dc") else (cur_mode[0] if cur_mode[0] in ("rank", "dc") else "rank")
            d_ = (conf.get(f"deck_{m_}", conf.get("deck", "")) or "").replace(DECK_PH, "").strip()
            if not d_:  # デッキを決めていない＝自動で判別したデッキ
                d_ = self.app.autodeck.verdict.get("me") or ""
            return d_

        def do_stop(reason):
            nonlocal rec, end_at, cooldown_until, armed, rec_manual
            self.send("status", "保存しています…", "info")
            started = rec.started_at
            ended = time.time()
            if reason == "試合終了" and end_best[1] is None and not end_best[2] and near_best[1]:
                end_best[1] = near_best[1]
                log(f"勝ち負けの画面ははっきり見えなかったけど、いちばん近かった「{RESULT_LABEL.get(near_best[1])}」にしました ({near_best[0]:.2f})")
            mode = rec_mode[0]
            tag = None
            if reason == "試合終了":  # 動画の名前の最後にモード（リプレイ・トレーニングはそれ）をつける
                tag = EXTRA_KINDS.get(end_best[2]) or MODE_LABEL.get(mode, "その他")
            path = rec.stop(tag=tag)
            end_best_kind = end_best[2]
            end_best_res = end_best[1]
            discard = bool(reason == "試合終了" and end_best_kind and not kind_allowed(end_best_kind))
            if discard and path:
                try:
                    os.remove(path)
                    log(f"{EXTRA_KINDS[end_best[2]]}は録画しない設定なので、動画を消しました: {path}")
                except Exception:
                    log("動画を消せませんでした: " + traceback.format_exc())
                path = None
            rec_mode[0] = None
            turn = rec_turn[0]
            rec_turn[0] = None
            final = rec_final[0]
            rec_final[0] = False
            coin_manual[0] = None
            self.send("coin", None)  # コイントスは次の試合に持ちこさない
            order = rec_order[0]
            rec_order[0] = None
            order_manual[0] = None
            self.send("order", None)  # 先攻・後攻も持ちこさない
            self.send("mode", cur_mode[0], cur_mode_name[0])  # リプレイの表示をもとのモードに戻す
            last_stop[0] = ended
            remember()
            if reason == "試合終了" and not discard:
                try:
                    rows = add_result(end_best[1], started, ended, deck_for(mode), path, kind=end_best[2], mode=mode, turn=turn, order=order,
                                      final=final)
                    write_result_note(conf, rows)
                    self.send("result", end_best[2] or end_best[1])
                except Exception:
                    log("戦績を書けません: " + traceback.format_exc())
            end_best[0], end_best[1], end_best[2] = 0.0, None, None
            near_best[0], near_best[1] = 0.0, None
            kind_from_start[0], kind_score[0] = False, 0.0
            novideo_ = bool(getattr(rec, "novideo", False))
            log(f"録画終了({reason}): {path}" if not novideo_ else f"試合終了の記録({reason})：録画なし")
            note = ""
            if conf.get("audio", True) and not rec.audio_ok:
                note = "（音は録れませんでした：" + (rec.audio_err or "PCの音が来ていません") + "）"
            rec = None
            end_at = None
            rec_manual = False
            if reason == "試合終了":
                # 結果画面で止めたので、開始の画面はもう出ていない：すぐ次の試合を見張る
                cooldown_until = 0.0
                armed = True
            else:
                cooldown_until = time.time() + 3
                armed = False
            if discard:
                self.send("status", f"{EXTRA_KINDS[end_best_kind]}だったので保存しませんでした", "discard")
            elif novideo_:
                self.send("saved", "", reason, "（録画なし・戦績だけ記録）")
                if conf.get("one_match_only") and reason != "手動":
                    conf["paused"] = True
                    self.send("paused", True)
            elif path:
                self.send("saved", path, reason, note)
                fb_ = bool(final and reason == "試合終了" and end_best_res == "win" and not end_best_kind)
                def after_save(p_=path, fb__=fb_):
                    make_board(os.path.dirname(p_), p_, fb__)  # 先に最終盤面を作ってから
                    gone = enforce_video_limit(conf, keep=p_)  # 保存先の上限を見る
                    if gone:
                        self.send("status", f"保存先が上限をこえたので、古い動画を{len(gone)}本消しました", "info")
                threading.Thread(target=after_save, daemon=True).start()
                if conf.get("one_match_only") and reason != "手動":
                    conf["paused"] = True
                    self.send("paused", True)
            else:
                self.send("status", "録画に失敗しました（md_recorder_log.txt を見てください）", "err")

        while not self.quit.is_set():
            now = time.time()
            # --- 画面からの指示
            try:
                while True:
                    c = self.cmds.get_nowait()
                    if c[0] == "reload":
                        templates = load_templates(conf)
                    elif c[0] == "set_order":
                        if rec is not None:
                            rec_order[0] = c[1]
                        else:
                            order_manual[0] = c[1]
                            if c[1] is None:
                                order_seen[0] = None
                        log(f"先攻・後攻を手で「{ORDER_LABEL.get(c[1], 'なし')}」にしました")
                    elif c[0] == "set_coin":
                        if rec is not None:
                            rec_turn[0] = c[1]
                        else:
                            coin_manual[0] = c[1]
                            if c[1] is None:
                                turn_seen[0] = None
                        log(f"コイントスを手で「{TURN_LABEL.get(c[1], 'なし')}」にしました")
                    elif c[0] == "set_mode" and c[1] in EXTRA_KINDS:
                        if rec is not None:
                            end_best[2] = c[1]
                            kind_from_start[0] = True
                        else:
                            manual_kind[0] = c[1]
                        log(f"手で「{EXTRA_KINDS[c[1]]}」にしました（次の録画／今の録画を{EXTRA_KINDS[c[1]]}として記録）")
                    elif c[0] == "set_mode":
                        cur_mode[0] = c[1]
                        cur_mode_name[0] = c[2] if len(c) > 2 else None
                        skipping[0] = None
                        replay_seen[0] = 0.0  # リプレイ・トレーニングの予定は取り消し
                        manual_kind[0] = None
                        if rec is not None:
                            rec_mode[0] = c[1]
                            if kind_from_start[0] and end_best[2] == "replay":
                                end_best[2] = None
                                kind_from_start[0] = False
                        log(f"モードを手で「{MODE_LABEL.get(c[1], 'なし')}」にしました")
                        remember()
                    elif c[0] == "toggle":
                        if rec:
                            do_stop("手動")
                        else:
                            if crect or hwnd:
                                rec = Recorder(conf, ffmpeg, conf["encoder"])
                                if rec.start(crect, hwnd):
                                    if rec.save_dir_changed:
                                        self.send("save_dir_changed", *rec.save_dir_changed)
                                    rec_manual = True
                                    end_at = None
                                    self.app.autodeck.reset()
                                    self.send("recording", rec.started_at, True, False)
                                else:
                                    rec = None
                                    self.send("status", "録画を始められませんでした（md_recorder_log.txt）", "err")
                            else:
                                self.send("status", "マスターデュエルの画面が見つかりません", "err")
                    elif c[0] == "quit":
                        if rec:
                            do_stop("終了")
                        return
            except queue.Empty:
                pass

            # --- ゲームが動いているか
            if pid is None or now - last_scan > 3:
                if pid is None or not psutil.pid_exists(pid):
                    if now - last_scan > 3:
                        pid = find_game_pid()
                        last_scan = now
                        hwnd = None
                        crect = None
                else:
                    last_scan = now
            if pid is None:
                skipping[0] = None
                if cur_mode[0] is not None:
                    cur_mode[0] = None  # ゲームを閉じたら忘れる
                    self.send("mode", None)
                if rec:
                    do_stop("ゲーム終了")
                self.send("state", "wait")
                time.sleep(1.0)
                continue
            if hwnd is None or now - last_win > 2:
                if hwnd is None or not (IS_WIN and user32.IsWindow(hwnd)):
                    hwnd = find_window_of_pid(pid)
                crect = client_rect(hwnd) if hwnd else None
                last_win = now

            # --- 録画中
            if rec:
                if not rec.alive():
                    do_stop("録画が止まった")
                    continue
                elapsed = now - rec.started_at
                es = 0.0
                img = None
                if not rec_manual:
                    try:
                        img = game_image(sct, hwnd, crect)
                    except Exception:
                        img = None
                    if img is not None and elapsed > 3:
                        self.app.autodeck.feed(img)  # ときどき場のカードを見て、デッキを判別する
                m_ = check_mode(img, now)
                if m_:
                    rec_mode[0] = m_
                    if elapsed > 15 and not rec_manual and (end_at is None or end_wait):
                        # 試合中には出ないメニューの画面が出た＝もう試合は終わってメニューに戻っている
                        log(f"録画中にメニューの画面（{MODE_LABEL.get(m_)}）が出たので、試合は終わったとみなします")
                        end_at = now + 0.5
                        end_wait = False
                if not kind_from_start[0]:
                    k_ = check_replay_hint(img, now)
                    if k_:
                        end_best[2] = k_
                        kind_from_start[0] = True
                if not rec_final[0] and check_final(img, now):
                    rec_final[0] = True
                if elapsed <= TURN_DURING_SEC:
                    t_ = check_turn(img, now)
                    if t_ and rec_turn[0] != t_:
                        rec_turn[0] = t_
                    o_ = check_order(img, now)
                    if o_ and rec_order[0] != o_:
                        rec_order[0] = o_
                if img is not None and elapsed > float(conf.get("before_end_ignore_sec", 3)):
                    sure = False     # 勝敗・リプレイ・トレーニングがはっきりする合図を見たか
                    vague = False    # 勝敗のつかない終わりの合図（FINISHED など）を見たか
                    for t in templates:
                        if t.kind != "end":
                            continue
                        try:
                            sc_ = t.score(img)
                        except Exception:
                            continue
                        if t.result in EXTRA_KINDS and sc_ < max(conf["threshold"], KIND_END_MIN):
                            # 確認ダイアログはどれも形が似ているので、リプレイ／トレーニング終了はきびしめに見る
                            if sc_ >= conf["threshold"] and now - last_kind_near[0] > 5:
                                log(f"{EXTRA_KINDS[t.result]}終了の合図に少し似ているけど、ちがう画面とみなしました ({sc_:.2f})")
                                last_kind_near[0] = now
                            continue
                        es = max(es, sc_)
                        if t.result in ("win", "lose", "draw") and sc_ >= conf["threshold"] - NEAR_MISS and sc_ > near_best[0]:
                            near_best[0], near_best[1] = sc_, t.result  # 少し届かなかった勝ち負けもおぼえておく
                        if sc_ >= conf["threshold"]:
                            if t.result in EXTRA_KINDS:
                                # 開始の合図で種類が決まっていたら上書きしない。決まっていなければいちばん似ていたもの
                                if not kind_from_start[0] and sc_ > kind_score[0]:
                                    end_best[2] = t.result
                                    kind_score[0] = sc_
                                sure = True
                            elif t.result in ("win", "lose", "draw"):
                                if sc_ > end_best[0]:
                                    end_best[0], end_best[1] = sc_, t.result
                                sure = True
                            else:
                                vague = True
                    after = float(conf.get("after_end_sec", 2))
                    if sure and (end_at is None or end_at > now + after):
                        if end_at is None or end_wait:
                            log(f"終わりの合図を見つけた ({es:.2f}, {RESULT_LABEL.get(end_best[1])}"
                                f"{'・' + EXTRA_KINDS[end_best[2]] if end_best[2] else ''})")
                        end_at = now + after
                        end_wait = False
                    elif vague and kind_from_start[0] and (end_at is None or end_wait):
                        # リプレイ／トレーニングと分かっている試合は勝ち負けの画面を待たずに止める
                        log(f"終わりの合図を見つけた ({es:.2f}・{EXTRA_KINDS.get(end_best[2], '')})")
                        end_at = now + after
                        end_wait = False
                    elif vague and end_at is None:
                        # 勝敗のつかない合図：勝ち負けの画面が出るまで少し待つ
                        end_at = now + max(after, VAGUE_END_WAIT)
                        end_wait = True
                        log(f"勝敗のつかない終わりの合図を見つけた ({es:.2f})。勝ち負けの画面を最大{VAGUE_END_WAIT}秒待ちます")
                if now - last_ui > 0.5:
                    self.send("scores", None, es)
                    last_ui = now
                if end_at is not None and now >= end_at:
                    do_stop("試合終了")
                elif elapsed > float(conf.get("max_minutes", 60)) * 60:
                    do_stop("長すぎるので停止")
                time.sleep(0.3 if img is None else 0.03)  # 勝ち負けの画面を見のがさないように速く見る
                continue

            # --- 見張り中
            if conf.get("paused"):
                self.send("state", "paused")
                time.sleep(0.5)
                continue
            if not crect:
                self.send("state", "nowin")
                time.sleep(0.5)
                continue
            starts = [t for t in templates if t.kind == "start" and not is_replay_hint(t)]
            if not starts:
                self.send("state", "notpl")
                time.sleep(0.5)
                continue
            ss = 0.0
            try:
                img = game_image(sct, hwnd, crect)
            except Exception:
                img = None
            check_mode(img, now)
            check_turn(img, now)
            check_order(img, now)
            check_replay_hint(img, now)
            if skipping[0]:
                # 録画しない試合の最中：終わりの合図か、モードの画面が出たら終わったとみなす
                done = now - skipping[1] > float(conf.get("max_minutes", 60)) * 60
                if img is not None and now - skipping[1] > float(conf.get("before_end_ignore_sec", 3)):
                    for t in templates:
                        if t.kind != "end":
                            continue
                        try:
                            sc_ = t.score(img)
                        except Exception:
                            continue
                        lim = max(conf["threshold"], KIND_END_MIN) if t.result in EXTRA_KINDS else conf["threshold"]
                        if sc_ >= lim:
                            done = True
                            break
                if done:
                    log(f"{EXTRA_KINDS[skipping[0]]}が終わったので、見張りにもどります（録画はしていません）")
                    skipping[0] = None
                    last_stop[0] = now
                    armed = True
                    cooldown_until = now + 3
                    self.send("mode", cur_mode[0], cur_mode_name[0])
                    self.send("status", "見張り中：試合が始まったら録画します", "info")
                time.sleep(0.05)
                continue
            start_kind = None  # いちばん似ていた開始の合図の種類（リプレイ再生開始など）
            for t in starts:
                if img is None:
                    break
                try:
                    sc_ = t.score(img)
                except Exception:
                    continue
                if sc_ > ss:
                    ss, start_kind = sc_, (t.result if t.result in EXTRA_KINDS else None)
            peak_ss = max(peak_ss, ss)
            if now - last_ui > 0.5:
                self.send("scores", peak_ss, None)  # 0.5秒のあいだでいちばん高かった数字を出す
                last_ui = now
                peak_ss = 0.0
            thr = conf["threshold"]
            if thr - 0.15 <= ss < thr and now - last_near_log > 3:
                log(f"開始の合図に近いけど足りない ({ss:.2f} / {thr:.2f})")
                last_near_log = now
            if ss < thr:
                armed = True
                start_hits = 0
            elif armed and now >= cooldown_until:
                start_hits += 1
            if start_hits >= 1:
                start_hits = 0
                log(f"開始の合図を見つけた ({ss:.2f}{'・' + EXTRA_KINDS[start_kind] if start_kind else ''})")
                # リプレイ／トレモかどうかを先に決める
                if start_kind is None and manual_kind[0]:
                    start_kind = manual_kind[0]
                if start_kind is None and replay_seen[0] > last_stop[0] and hint_kind[0]:
                    start_kind = hint_kind[0]  # 前の試合のあとにリプレイ／トレモの画面を通った
                    log(f"{EXTRA_KINDS[start_kind]}の画面を通ったあとなので、この録画は{EXTRA_KINDS[start_kind]}にします")
                if start_kind and not kind_allowed(start_kind):
                    # 録画しない設定：終わりの合図が出るまで待つだけ
                    manual_kind[0] = None
                    skipping[0], skipping[1] = start_kind, now
                    log(f"{EXTRA_KINDS[start_kind]}は録画しない設定なので、録画せずに終わるのを待ちます")
                    self.send("status", f"{EXTRA_KINDS[start_kind]}なので録画しません（終わるのを待っています）", "info")
                    continue
                mode_off = (start_kind is None and
                            ((cur_mode[0] == "rank" and not conf.get("rec_rank", True)) or
                             (cur_mode[0] == "dc" and not conf.get("rec_dc", True))))
                if mode_off:
                    log(f"{MODE_LABEL.get(cur_mode[0])}は録画しない設定なので、戦績だけ記録します")
                rec = (NullRecorder if conf.get("no_video") or mode_off else Recorder)(conf, ffmpeg, conf["encoder"])
                if rec.start(crect, hwnd):
                    if rec.save_dir_changed:
                        self.send("save_dir_changed", *rec.save_dir_changed)
                    rec_manual = False
                    end_at = None
                    manual_kind[0] = None
                    end_best[0], end_best[1], end_best[2] = 0.0, None, start_kind
                    kind_from_start[0] = start_kind is not None
                    if start_kind:
                        self.send("mode", start_kind)  # 今のモードに「リプレイ」「トレーニング」と出す
                    kind_score[0] = 0.0
                    # 覚えているモード（最後に通ったモードの画面）をつける
                    rec_mode[0] = cur_mode[0]
                    # 始まる前（前の試合のあと）に見たコイントスの合図を使う
                    fresh = turn_seen[0] and turn_seen[1] > last_stop[0] and now - turn_seen[1] <= TURN_BEFORE_SEC
                    rec_turn[0] = coin_manual[0] or (turn_seen[0] if fresh else None)
                    coin_manual[0] = None
                    self.send("coin", rec_turn[0])
                    fresh_o = order_seen[0] and order_seen[1] > last_stop[0] and now - order_seen[1] <= TURN_BEFORE_SEC
                    rec_order[0] = order_manual[0] or (order_seen[0] if fresh_o else None)
                    order_manual[0] = None
                    self.send("order", rec_order[0])
                    rec_start_armed, rec_start_hits = False, 0
                    self.app.autodeck.reset()
                    self.send("recording", rec.started_at, False, bool(getattr(rec, "novideo", False)))
                else:
                    rec = None
                    cooldown_until = now + 10
                    self.send("status", "録画を始められませんでした（md_recorder_log.txt）", "err")
                continue
            self.send("state", "watch")
            # 見張り中（試合の外）は少しゆっくり見る：1秒に7回くらい（開始の合図は1回見えれば録画を始める）
            # 試合中（録画中）は今まで通り速く見て、勝ち負けの画面を見のがさない
            took = time.time() - now
            time.sleep(max(0.03, WATCH_INTERVAL - took))


# ------------------------------------------------------------ F8 キー（ゲーム中でも効く）
class HotkeyThread(threading.Thread):
    VK_F8 = 0x77

    def __init__(self, inbox):
        super().__init__(daemon=True)
        self.inbox = inbox
        self.tid = None

    def run(self):
        if not IS_WIN:
            return
        self.tid = kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, 0x4000, self.VK_F8):
            log("F8 を登録できませんでした（ほかのソフトが使っているかも）")
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:  # WM_HOTKEY
                self.inbox.put(("hotkey",))
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self.tid:
            user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)


# ------------------------------------------------------------ 合図の登録画面
class RegisterDialog(tk.Toplevel):
    def __init__(self, app, img):
        super().__init__(app.root)
        self.app = app
        self.img = img
        self.title("合図にする部分を囲んでください")
        self.attributes("-topmost", True)
        W, H = img.size
        sw = self.winfo_screenwidth() - 120
        shh = self.winfo_screenheight() - 470  # 下のボタンの段がかならず見えるように、絵は小さめ
        self.s = min(1.0, sw / W, max(200, shh) / H)
        self.disp = img.resize((max(1, int(W * self.s)), max(1, int(H * self.s))), Image.BILINEAR)
        self.tkimg = ImageTk.PhotoImage(self.disp)

        # ボタンの段は先に下へ置く（絵が大きくても画面の外に出ない）
        panel = tk.Frame(self)
        panel.pack(side="bottom", fill="x", padx=8, pady=(4, 8))

        def row(title):
            f = tk.Frame(panel)
            f.pack(fill="x", pady=2)
            tk.Label(f, text=title, width=26, anchor="w").pack(side="left")
            return f

        def btn(f, text, bg, cmd):
            tk.Button(f, text=text, bg=bg, command=cmd).pack(side="left", padx=3)

        top = tk.Frame(panel)
        top.pack(fill="x", pady=(0, 4))
        tk.Label(top, text="名前（なくてもOK）：").pack(side="left")
        self.name = tk.StringVar(value="")
        tk.Entry(top, textvariable=self.name, width=20).pack(side="left")
        tk.Button(top, text="やめる", command=self.destroy).pack(side="right")

        f = row("▶ 開始の合図（録画を始める）")
        btn(f, "▶ 試合開始", "#d6f5d6", lambda: self.save("start"))
        f = row("■ 終わりの合図（録画を止める）")
        btn(f, "⭕ 勝ち（WIN）", "#f5d6d6", lambda: self.save("end", "win"))
        btn(f, "❌ 負け（LOSE）", "#f5d6d6", lambda: self.save("end", "lose"))
        btn(f, "■ 勝敗なし", "#f5d6d6", lambda: self.save("end"))
        btn(f, "🎞 リプレイ終了", "#e3dcf5", lambda: self.save("end", "replay"))
        btn(f, "🏋 トレーニング終了", "#dcecf5", lambda: self.save("end", "training"))
        f = row("◇ リプレイ・トレモ（覚えるだけ）")
        btn(f, "🎞 リプレイ再生開始", "#e3dcf5", lambda: self.save("start", "replay"))
        btn(f, "🏋 トレモ開始", "#dcecf5", lambda: self.save("start", "training"))
        f = row("◆ モード（覚えておく）")
        btn(f, "🏆 ランク", "#f5ecd0", lambda: self.save("mode", "rank"))
        btn(f, "🎖 DC", "#f5ecd0", lambda: self.save("mode", "dc"))
        btn(f, "🎲 その他", "#f5ecd0", lambda: self.save("mode", "other"))
        btn(f, "🎪 イベント", "#f5ecd0", lambda: self.save("mode", "event", "イベント", wide=True))
        btn(f, "🏠 ルームマッチ", "#f5ecd0", lambda: self.save("mode", "room", "ルームマッチ"))
        btn(f, "🏆 レート戦（ランク）", "#f5ecd0", lambda: self.save("mode", "rank", "レート戦", wide=True))
        f = row("◇ コイントス")
        btn(f, "🪙 コイントス勝ち", "#f5f0d0", lambda: self.save("turn", "win"))
        btn(f, "🪙 コイントス負け", "#f5f0d0", lambda: self.save("turn", "lose"))
        f = row("◇ 先攻・後攻")
        btn(f, "⏫ 先攻", "#e0f0e0", lambda: self.save("order", "first"))
        btn(f, "⏬ 後攻", "#e0f0e0", lambda: self.save("order", "second"))
        f = row("◇ 決まり手（勝った試合の最終盤面を、攻撃の前にする）")
        btn(f, "⚔ FINAL BLOW", "#f5e0d0", lambda: self.save("final"))

        tk.Label(self, text="マウスでドラッグして、合図にする部分（例：「WIN」「LOSE」の文字や、試合開始のときだけ出るロゴ）を四角で囲んでから、下のボタンを押してください。\n"
                            "背景が動く所はさけて、文字やマークだけをきっちり囲むとよく当たります。",
                 justify="left").pack(side="top", anchor="w", padx=8, pady=4)
        self.cv = tk.Canvas(self, width=self.disp.size[0], height=self.disp.size[1], cursor="crosshair", highlightthickness=0)
        self.cv.pack(side="top", padx=8)
        self.cv.create_image(0, 0, image=self.tkimg, anchor="nw")
        self.rect_id = None
        self.p0 = None
        self.sel = None
        self.cv.bind("<ButtonPress-1>", self.on_down)
        self.cv.bind("<B1-Motion>", self.on_drag)
        self.cv.bind("<ButtonRelease-1>", self.on_up)
        self.update_idletasks()
        try:  # 画面の上のほうに出す
            self.geometry(f"+{max(0, (self.winfo_screenwidth() - self.winfo_reqwidth()) // 2)}+10")
        except Exception:
            pass
        self.lift()
        self.focus_force()

    def on_down(self, e):
        self.p0 = (e.x, e.y)
        if self.rect_id:
            self.cv.delete(self.rect_id)
        self.rect_id = self.cv.create_rectangle(e.x, e.y, e.x, e.y, outline="#ff2d55", width=2)

    def on_drag(self, e):
        if self.p0:
            self.cv.coords(self.rect_id, self.p0[0], self.p0[1], e.x, e.y)

    def on_up(self, e):
        if not self.p0:
            return
        x0, x1 = sorted((self.p0[0], e.x))
        y0, y1 = sorted((self.p0[1], e.y))
        dw, dh = self.disp.size
        x0, x1 = max(0, x0), min(dw, x1)
        y0, y1 = max(0, y0), min(dh, y1)
        if x1 - x0 < 6 or y1 - y0 < 6:
            self.sel = None
            return
        self.sel = (x0 / dw, y0 / dh, x1 / dw, y1 / dh)

    def save(self, kind, result=None, default_name=None, wide=False):
        if not self.sel:
            messagebox.showinfo(APP_NAME, "先にマウスで四角く囲んでください。", parent=self)
            return
        W, H = self.img.size
        fx0, fy0, fx1, fy1 = self.sel
        crop = self.img.crop((int(fx0 * W), int(fy0 * H), int(fx1 * W), int(fy1 * H)))
        os.makedirs(TPL_DIR, exist_ok=True)
        fname = f"{kind}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        crop.save(os.path.join(TPL_DIR, fname))
        name = self.name.get().strip() or default_name or ({"replay": "リプレイ再生開始", "training": "トレーニング開始"}.get(result, "開始の合図")
                                            if kind == "start" else
                                            MODE_LABEL.get(result, "モード") + "の画面" if kind == "mode" else
                                            "コイントス" + TURN_LABEL.get(result, "") + "の画面" if kind == "turn" else
                                            ORDER_LABEL.get(result, "") + "の画面" if kind == "order" else
                                            "FINAL BLOW" if kind == "final" else
                                            {"win": "WIN", "lose": "LOSE", "replay": "リプレイ終了", "training": "トレーニング終了"}.get(result, "終わりの合図"))
        self.app.conf["templates"].append({"kind": kind, "name": name, "file": fname, "result": result,
                                           "rect": [round(v, 5) for v in self.sel], **({"wide": True} if wide else {})})
        save_conf(self.app.conf)
        self.app.refresh_tpls()
        self.app.watcher.cmds.put(("reload",))
        self.destroy()


# ------------------------------------------------------------ 盤面のマスを確認する画面
class ZoneCheckWindow(tk.Toplevel):
    """相手のマス（相手のカードを探す場所）が、ゲーム画面のどこになるかを四角で見せる"""

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("盤面のマスを確認")
        self.tkimg = None
        bar = tk.Frame(self)
        bar.pack(fill="x", padx=8, pady=(8, 4))
        tk.Button(bar, text="📷 今のゲーム画面を撮る", command=self.shoot).pack(side="left")
        tk.Button(bar, text="🖼 画像を開く（最終盤面など）", command=self.open_file).pack(side="left", padx=(6, 0))
        tk.Button(bar, text="閉じる", command=self.destroy).pack(side="right")
        tk.Label(self, text="赤い四角＝相手のカードの場所（モンスター5・魔法罠5・フィールド魔法1）。点線は守備表示（横向き）のとき。\n"
                            "まん中のエクストラ2マスは、相手のカードなら赤・自分のカードなら青・空なら灰色。四角がマスからずれていたら教えてください。",
                 justify="left", fg="#444").pack(anchor="w", padx=8)
        self.info = tk.Label(self, text="", justify="left", anchor="w")
        self.info.pack(fill="x", padx=8, pady=(2, 4))
        self.cv = tk.Canvas(self, width=960, height=540, bg="#222", highlightthickness=0)
        self.cv.pack(padx=8, pady=(0, 8))
        self.lift()
        self.focus_force()
        if find_game_pid():
            self.after(100, self.shoot)
        else:
            self.info.config(text="ゲームが動いていないので、「画像を開く」から最終盤面などの画像を選んでください。")

    def shoot(self):
        try:
            pid = find_game_pid()
            hwnd = find_window_of_pid(pid) if pid else None
            if not hwnd:
                self.info.config(text="マスターデュエルの画面が見つかりません。ゲームを起動してから押すか、画像を開いてください。")
                return
            img = window_image(hwnd)
            if img is None:
                cr = client_rect(hwnd)
                with mss.mss() as sct:
                    img = grab(sct, *cr) if cr else None
            if img is None:
                self.info.config(text="ゲーム画面を撮れませんでした。")
                return
            self.show(img, "今のゲーム画面")
        except Exception as e:
            self.info.config(text=f"撮れませんでした：{e}")

    def open_file(self):
        d0 = os.path.join(self.app.conf.get("save_dir", ""), BOARD_DIR)
        p = filedialog.askopenfilename(parent=self, title="ゲーム画面の画像を選ぶ", initialdir=d0 if os.path.isdir(d0) else None,
                                       filetypes=[("画像", "*.png *.jpg *.jpeg *.bmp *.webp"), ("すべて", "*.*")])
        if not p:
            return
        try:
            self.show(Image.open(p).convert("RGB"), os.path.basename(p))
        except Exception as e:
            self.info.config(text=f"開けませんでした：{e}")

    def show(self, img, title):
        W, H = img.size
        s = min(960 / W, 540 / H)
        dw, dh = max(1, int(W * s)), max(1, int(H * s))
        self.tkimg = ImageTk.PhotoImage(img.resize((dw, dh), Image.BILINEAR))
        self.cv.config(width=dw, height=dh)
        self.cv.delete("all")
        self.cv.create_image(0, 0, image=self.tkimg, anchor="nw")
        owners = []
        for name, (x0, y0, x1, y1) in opp_zone_rects(lying=True):  # 守備表示（横向き）のときの四角は点線で
            self.cv.create_rectangle(x0 * dw, y0 * dh, x1 * dw, y1 * dh, outline="#ffb0c0", width=1, dash=(3, 3))
        for name, (x0, y0, x1, y1) in opp_zone_rects():
            col = "#ff2d55"
            if name.startswith("エクストラ"):
                o = emz_owner(img, name)
                owners.append(f"{name}：{o or '空'}")
                col = {"相手": "#ff2d55", "自分": "#3a8dff"}.get(o, "#9a9a9a")
            self.cv.create_rectangle(x0 * dw, y0 * dh, x1 * dw, y1 * dh, outline=col, width=2)
            self.cv.create_text((x0 + x1) / 2 * dw, y1 * dh - 2, text=name.replace("モンスター", "モ").replace("魔法罠", "魔罠"),
                                fill="white", anchor="s", font=("Yu Gothic UI", 8, "bold"))
        warn = ""
        if abs(W / H - 16 / 9) > 0.02:
            warn = f"\n⚠ 画面の形が 16:9 ではありません（{W}×{H}）。四角がずれているかもしれません"
        self.info.config(text=f"{title}（{W}×{H}）　" + "　".join(owners) + warn)


# ------------------------------------------------------------ 通知領域（時計の横）のアイコン
def pythonexe_path():
    d, b = os.path.split(sys.executable)
    p = os.path.join(d, "python.exe")
    return p if os.path.exists(p) else sys.executable


class Tray:
    """pystray があれば通知領域にアイコンを出す。なければ自動で入れてみる"""

    def __init__(self, app):
        self.app = app
        self.icon = None
        self.ready = False
        self.told = False
        threading.Thread(target=self._setup, daemon=True).start()

    def _setup(self):
        try:
            try:
                import pystray  # noqa
            except ImportError:
                log("pystray を入れます")
                subprocess.run([pythonexe_path(), "-m", "pip", "install", "-q", "pystray"],
                               capture_output=True, timeout=300, creationflags=NO_WINDOW)
                import importlib
                importlib.invalidate_caches()
            import pystray
            from pystray import Menu, MenuItem as Item
            q = self.app.inbox
            img = Image.open(make_icon() or ICON_PATH)
            menu = Menu(
                Item("開く", lambda *a: q.put(("tray", "open")), default=True),
                Item("戦績を見る", lambda *a: q.put(("tray", "results"))),
                Item("手動で録画 開始／停止（F8）", lambda *a: q.put(("tray", "toggle"))),
                Item("見張りを休む", lambda *a: q.put(("tray", "pause")),
                     checked=lambda item: bool(self.app.conf.get("paused"))),
                Menu.SEPARATOR,
                Item("再起動", lambda *a: q.put(("tray", "restart"))),
                Item("終了", lambda *a: q.put(("tray", "quit"))),
            )
            self.icon = pystray.Icon("MD録画", img, "MD録画", menu)
            self.icon.run_detached()
            self.ready = True
            q.put(("tray", "ready"))
        except Exception:
            log("通知領域のアイコンを出せませんでした: " + traceback.format_exc())

    def set_title(self, text):
        if self.icon is not None:
            try:
                self.icon.title = ("MD録画：" + text)[:120]
            except Exception:
                pass

    def notify(self, text):
        if self.icon is not None:
            try:
                self.icon.notify(text, "MD録画")
            except Exception:
                pass

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass


# ------------------------------------------------------------ 戦績の画面
class ResultsWindow(tk.Toplevel):
    COLORS = {"勝ち": "#2fb36b", "負け": "#e0485a", "引き分け": "#9aa3b2"}

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("マスターデュエル 戦績")
        self.geometry("960x700")
        self.minsize(620, 480)
        try:
            if os.path.exists(ICON_PATH):
                self.iconbitmap(ICON_PATH)
        except Exception:
            pass

        top = tk.Frame(self)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="期間").pack(side="left")
        self.v_period = tk.StringVar(value="全部")
        cb = ttk.Combobox(top, textvariable=self.v_period, values=["今日", "7日", "30日", "全部"], width=6, state="readonly")
        cb.pack(side="left", padx=(4, 12))
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        tk.Label(top, text="デッキ").pack(side="left")
        self.v_deck = tk.StringVar(value="すべて")
        self.cb_deck = ttk.Combobox(top, textvariable=self.v_deck, values=["すべて"], width=16, state="readonly")
        self.cb_deck.pack(side="left", padx=4)
        self.cb_deck.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        tk.Label(top, text="  モード").pack(side="left")
        modes_ = ["すべて", "ランク＆DC", "ランク", "DC", "イベント", "ルームマッチ", "リプレイ", "トレーニング", "その他"]
        saved_mode = app.conf.get("results_mode", "すべて")
        self.v_mode = tk.StringVar(value=saved_mode if saved_mode in modes_ else "すべて")  # 前回選んだモード
        cbm = ttk.Combobox(top, textvariable=self.v_mode, values=modes_, width=11, state="readonly")
        cbm.pack(side="left", padx=4)
        cbm.bind("<<ComboboxSelected>>", lambda e: self.on_mode_filter())
        tk.Label(top, text="  コイン").pack(side="left")
        self.v_turn = tk.StringVar(value="すべて")
        cbt = ttk.Combobox(top, textvariable=self.v_turn, values=["すべて", "勝ち", "負け", "不明"], width=5, state="readonly")
        cbt.pack(side="left", padx=4)
        cbt.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        tk.Label(top, text="  先後").pack(side="left")
        self.v_order = tk.StringVar(value="すべて")
        cbo = ttk.Combobox(top, textvariable=self.v_order, values=["すべて", "先攻", "後攻", "不明"], width=5, state="readonly")
        cbo.pack(side="left", padx=4)
        cbo.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        tk.Label(top, text="  相手").pack(side="left")
        self.v_opp = tk.StringVar(value="すべて")
        self.cb_opp = ttk.Combobox(top, textvariable=self.v_opp, values=["すべて"], width=14, state="readonly")
        self.cb_opp.pack(side="left", padx=4)
        self.cb_opp.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.v_ht_an = tk.BooleanVar(value=bool(app.conf.get("results_ht_analysis", False)))
        self.ht_pick = None  # 分析の表で選んだ誘発（その誘発があった試合だけ一覧に出す）
        self.v_show_arc = tk.BooleanVar(value=False)  # チェックは下の「📦 アーカイブ／戻す」のとなり
        self.v_kind = tk.StringVar(value="すべて")  # 「種類」の絞りこみはモードと同じなので画面には出さない

        # まとめ
        self.lbl_big = tk.Label(self, text="", font=("Yu Gothic UI", 18, "bold"), anchor="w")
        self.lbl_big.pack(fill="x", padx=12)
        self.stats_tbl = tk.Frame(self)
        self.stats_tbl.pack(fill="x", padx=12, pady=(2, 0))
        self.lbl_small = tk.Label(self, text="", font=("Yu Gothic UI", 9), anchor="w", justify="left", fg="#777")
        sr_ = tk.Frame(self)
        sr_.pack(fill="x", padx=12, pady=(6, 0))
        tk.Label(sr_, text="直近の結果（左が新しい → 右が古い）", fg="#666", anchor="w").pack(side="left")
        self.chk_ht_an = tk.Checkbutton(sr_, text="🏷 誘発を分析", variable=self.v_ht_an, command=self.on_ht_analysis)
        self.chk_ht_an.pack(side="right")  # 上の絞りこみの行だと見切れるので、ここに置く
        self.cv = tk.Canvas(self, height=34, highlightthickness=0, bg=self.cget("bg"))
        self.cv.pack(fill="x", padx=12, pady=(2, 6))
        self.cv.bind("<Configure>", lambda e: self.draw_streak())

        # 誘発の分析（チェックを入れたときだけ出す）
        self.ht_panel = tk.LabelFrame(self, text=" 🏷 誘発の分析（行をクリックすると、その誘発があった試合だけ下の一覧に出す） ")
        self.lbl_ht_sum = tk.Label(self.ht_panel, text="", anchor="w", justify="left")
        self.lbl_ht_sum.pack(fill="x", padx=8, pady=(2, 2))
        hf = tk.Frame(self.ht_panel)
        hf.pack(fill="x", padx=8, pady=(0, 4))
        hcols = ("tag", "n", "share", "wl", "rate", "rate_no", "diff")
        self.ht_tree = ttk.Treeview(hf, columns=hcols, show="headings", height=7, selectmode="none")
        for c, t, w, a in [("tag", "誘発", 80, "w"), ("n", "見た試合", 70, "center"), ("share", "割合", 60, "center"),
                           ("wl", "勝敗", 90, "center"), ("rate", "勝率", 60, "center"),
                           ("rate_no", "なかった試合の勝率", 130, "center"), ("diff", "差", 70, "center")]:
            self.ht_tree.heading(c, text=t)
            self.ht_tree.column(c, width=w, minwidth=30, anchor=a, stretch=False)
        hsb = ttk.Scrollbar(hf, orient="vertical", command=self.ht_tree.yview)
        self.ht_tree.configure(yscrollcommand=hsb.set)
        self.ht_tree.pack(side="left")
        hsb.pack(side="left", fill="y")
        self.ht_tree.tag_configure("up", foreground="#1d8a50")
        self.ht_tree.tag_configure("down", foreground="#c4303f")
        self.ht_tree.tag_configure("pick", background="#ffd27a")
        self.ht_tree.bind("<ButtonRelease-1>", self.on_ht_click)
        hn = tk.Frame(hf)
        hn.pack(side="left", fill="y", padx=(10, 0))
        tk.Label(hn, text="割合＝誘発を記録した試合（「なし」もふくむ）のうち、\n　　　その誘発を見た試合の割合\n"
                          "差＝その誘発があった試合の勝率 −\n　　なかった試合の勝率（緑＝勝ちやすい・赤＝負けやすい）\n"
                          "誘発を記録していない試合（記録忘れ）は数えません\n"
                          "期間・デッキ・モードなど上の絞りこみに合わせて数えます",
                 fg="#666", justify="left", anchor="nw").pack(anchor="nw")
        self.btn_ht_clear = tk.Button(hn, text="誘発の絞りこみを外す", command=lambda: self.pick_ht(None))

        # 一覧
        lf = tk.Frame(self)
        lf.pack(fill="both", expand=True, padx=10)
        self._lf_list = lf
        cols = ("no", "arc", "date", "time", "mode", "turn", "order", "result", "dur", "deck", "opp", "memo", "video", "ht")
        self.tree = ttk.Treeview(lf, columns=cols, show="headings", selectmode="extended")
        for c, t, w, a in [("no", "No.", 58, "center"), ("arc", "📦", 36, "center"), ("date", "日付", 84, "center"), ("time", "時刻", 46, "center"), ("mode", "モード", 72, "center"), ("turn", "コイン", 58, "center"), ("order", "先後", 42, "center"), ("result", "結果", 74, "center"),
                           ("dur", "試合時間", 75, "center"), ("deck", "デッキ", 120, "w"), ("opp", "相手のデッキ", 120, "w"), ("memo", "メモ", 44, "center"), ("video", "動画", 180, "w"), ("ht", "誘発", 200, "w")]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, minwidth=30, anchor=a, stretch=False)  # はばは固定（入りきらないときは横に動かす）
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        hb = ttk.Scrollbar(lf, orient="horizontal", command=self.tree.xview)  # 横に動かすバー
        self.tree.configure(yscrollcommand=sb.set, xscrollcommand=hb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        hb.grid(row=1, column=0, sticky="ew")
        lf.rowconfigure(0, weight=1)
        lf.columnconfigure(0, weight=1)
        # Shift＋ホイールでも横に動かせる
        self.tree.bind("<Shift-MouseWheel>", lambda e: (self.tree.xview_scroll(-60 if e.delta > 0 else 60, "units"), "break")[1])
        self.tree.tag_configure("勝ち", foreground="#1d8a50")
        self.tree.tag_configure("負け", foreground="#c4303f")
        self.tree.tag_configure("リプレイ", foreground="#7a5fc0")
        self.tree.tag_configure("トレーニング", foreground="#2f7fb0")
        self.tree.tag_configure("アーカイブ", foreground="#a0a0a0")  # アーカイブした試合はうすく
        self.tree.bind("<Double-1>", lambda e: self.open_video())
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)
        for seq in ("<Control-a>", "<Control-A>"):  # Ctrl+A で一覧の試合を全部選ぶ
            self.bind(seq, self.select_all)
            self.tree.bind(seq, self.select_all)
        self.bind("<Button-1>", self.on_click_outside, add="+")

        # 下のボタン（下から順に先に置くので、窓が小さくても見切れない）
        tk.Label(self, text="ダブルクリックで動画を開きます。Shift／Ctrl を押しながら選ぶと、まとめて変えられます。",
                 fg="#777", anchor="w").pack(side="bottom", fill="x", padx=12, pady=(0, 8), before=lf)
        chg = tk.LabelFrame(self, text=" 選んだ試合を変える ")
        chg.pack(side="bottom", fill="x", padx=10, pady=(0, 6), before=lf)

        def group(parent, title, width=6):
            f = tk.Frame(parent)
            tk.Label(f, text=title, width=width, anchor="w", fg="#444").pack(side="left")
            return f

        r1 = tk.Frame(chg)
        r1.pack(fill="x", padx=6, pady=(4, 2))
        g = group(r1, "結果")
        g.pack(side="left")
        for lab in ("勝ち", "負け", "引き分け"):
            tk.Button(g, text=lab, width=6, command=lambda lab=lab: self.set_result(lab)).pack(side="left", padx=2)
        g = group(r1, "コイン", 5)
        g.pack(side="left", padx=(18, 0))
        for lab in ("勝ち", "負け"):
            tk.Button(g, text=f"🪙 {lab}", command=lambda lab=lab: self.set_turn(lab)).pack(side="left", padx=2)
        g = group(r1, "先後", 4)
        g.pack(side="left", padx=(18, 0))
        for lab in ("先攻", "後攻"):
            tk.Button(g, text=lab, width=5, command=lambda lab=lab: self.set_order(lab)).pack(side="left", padx=2)

        r2 = tk.Frame(chg)
        r2.pack(fill="x", padx=6, pady=2)
        g = group(r2, "モード")
        g.pack(side="left")
        for lab in ("ランク", "DC", "イベント", "ルームマッチ", "その他", "リプレイ", "トレーニング"):
            tk.Button(g, text=f"{MODE_ICON[lab]} {lab}", command=lambda lab=lab: self.set_mode(lab)).pack(side="left", padx=2)

        r3 = tk.Frame(chg)
        r3.pack(fill="x", padx=6, pady=(2, 6))
        g = group(r3, "デッキ")
        g.pack(side="left")
        tk.Label(g, text="🃏 自分のデッキ").pack(side="left")
        self.v_set_deck = tk.StringVar(value="")
        self.cb_set_deck = ttk.Combobox(g, textvariable=self.v_set_deck, width=20)
        self.cb_set_deck.pack(side="left", padx=4)
        self.cb_set_deck.bind("<<ComboboxSelected>>", lambda e: self.apply_deck())
        self.cb_set_deck.bind("<Return>", lambda e: self.apply_deck())
        tk.Label(g, text="　🆚 相手のデッキ").pack(side="left", padx=(8, 0))
        self.v_set_opp = tk.StringVar(value="")
        self.cb_set_opp = ttk.Combobox(g, textvariable=self.v_set_opp, values=opp_names(self.app.conf), width=24)
        self.cb_set_opp.pack(side="left", padx=4)
        self.cb_set_opp.bind("<<ComboboxSelected>>", lambda e: self.apply_opp())
        self.cb_set_opp.bind("<Return>", lambda e: self.apply_opp())


        bar = tk.Frame(self)
        bar.pack(side="bottom", fill="x", padx=10, pady=(6, 6), before=chg)
        tk.Button(bar, text="▶ 動画を見る", command=self.open_video).pack(side="left")
        tk.Button(bar, text="🖼 最終盤面", command=self.open_board).pack(side="left", padx=(4, 0))
        tk.Button(bar, text="📝 メモ", command=self.open_memo).pack(side="left", padx=(4, 0))
        self.v_autoclose = tk.BooleanVar(value=bool(self.app.conf.get("results_autoclose", True)))
        tk.Checkbutton(bar, text="ほかをクリックしたら閉じる", variable=self.v_autoclose,
                       command=self.on_autoclose).pack(side="left", padx=(10, 0))
        self._seen_front = False
        # 戦績画面を一度でもさわったら「見ていた」とする（前に出なかったときでも、外をクリックしたら閉じられるように）
        self.bind("<FocusIn>", lambda e: setattr(self, "_seen_front", True), add="+")
        self.bind("<Button-1>", lambda e: setattr(self, "_seen_front", True), add="+")
        self.after(500, self.watch_front)
        self.after(50, lambda: (self.lift(), self.focus_force()))  # 開いたら前に出す
        tk.Button(bar, text="🗑 動画を消す", command=self.delete_videos).pack(side="right")
        tk.Button(bar, text="記録を消す", command=self.delete_rows).pack(side="right", padx=(0, 6))
        tk.Button(bar, text="📦 アーカイブ／戻す", command=self.toggle_archive).pack(side="right", padx=(0, 6))
        tk.Checkbutton(bar, text="アーカイブも表示", variable=self.v_show_arc,
                       command=self.refresh).pack(side="right", padx=(0, 4))
        self.rows = []
        self.view = []
        self.refresh()

    def on_ht_analysis(self):
        self.app.conf["results_ht_analysis"] = bool(self.v_ht_an.get())
        save_conf(self.app.conf)
        if not self.v_ht_an.get():
            self.ht_pick = None
        self.refresh()

    def on_ht_click(self, event):
        iid = self.ht_tree.identify_row(event.y)
        if not iid:
            return
        tag = self.ht_tree.set(iid, "tag")
        self.pick_ht(None if tag == self.ht_pick else tag)  # 同じ行をもう一度クリックで外す

    def pick_ht(self, tag):
        self.ht_pick = tag
        self.refresh()

    def show_ht_analysis(self, rows):
        """誘発ごとに、見た試合の数・割合・その試合の勝率を出す"""
        if not self.v_ht_an.get():
            self.ht_panel.pack_forget()
            return
        if not self.ht_panel.winfo_manager():
            self.ht_panel.pack(fill="x", padx=10, pady=(0, 6), before=self._lf_list)
        games = [r for r in rows if not is_replay(r)]
        rec = [r for r in games if ht_recorded(r)]  # 誘発を記録した試合（「なし」もふくむ）
        tagged = [r for r in rec if ht_tags(r)]
        none_ = [r for r in rec if not ht_tags(r)]
        unrec = [r for r in games if not ht_recorded(r)]
        self.ht_tree.delete(*self.ht_tree.get_children())
        if not rec:
            self.lbl_ht_sum.config(text="この絞りこみの試合には、まだ誘発を記録していません（直前の試合や今の試合の「🏷」ボタンでつけられます。見なかったときは「なし」）")
            self.btn_ht_clear.pack_forget()
            return
        self.lbl_ht_sum.config(text=f"誘発あり：{len(tagged)}試合　{tally_text(tagged)}　／　"
                                    f"誘発なし：{len(none_)}試合　{tally_text(none_)}　／　"
                                    f"記録していない：{len(unrec)}試合（分析には数えない）")
        order = list(HANDTRAPS)
        counts = {}
        for r in tagged:
            for t in ht_tags(r):
                counts[t] = counts.get(t, 0) + 1
        names = sorted(counts, key=lambda t: (-counts[t], order.index(t) if t in order else 99))

        def pct(rs):
            w, l, d, rate = tally(rs)
            return (w / (w + l) * 100) if (w + l) else None
        for t in names:
            with_ = [r for r in tagged if t in ht_tags(r)]
            without = [r for r in rec if t not in ht_tags(r)]  # 「なし」の試合もふくむ（記録していない試合は数えない）
            w, l, d, rate = tally(with_)
            a, b = pct(with_), pct(without)
            diff = f"{a - b:+.0f}" if a is not None and b is not None else "-"
            tags = []
            if a is not None and b is not None and abs(a - b) >= 10:
                tags.append("up" if a > b else "down")
            if t == self.ht_pick:
                tags.append("pick")
            self.ht_tree.insert("", "end", iid="ht_" + t, tags=tuple(tags), values=(
                t, len(with_), f"{len(with_) / len(rec) * 100:.0f}%", f"{w}勝{l}敗" + (f"{d}分" if d else ""),
                rate, f"{b:.0f}%" if b is not None else "-", diff))
        if self.ht_pick:
            self.btn_ht_clear.pack(anchor="w", pady=(6, 0))
        else:
            self.btn_ht_clear.pack_forget()

    def on_mode_filter(self):
        self.app.conf["results_mode"] = self.v_mode.get()  # 次に開いたときも同じモードにする
        save_conf(self.app.conf)
        self.refresh()

    def filtered(self, rows):
        if not self.v_show_arc.get():  # アーカイブした試合は、チェックを入れたときだけ出す
            rows = [r for r in rows if not is_archived(r)]
        p = self.v_period.get()
        today = datetime.date.today()
        if p != "全部":
            days = {"今日": 0, "7日": 6, "30日": 29}[p]
            since = (today - datetime.timedelta(days=days)).strftime("%Y-%m-%d")
            rows = [r for r in rows if r.get("日付", "") >= since]
        md = self.v_mode.get()
        if md == "ランク＆DC":
            rows = [r for r in rows if mode_of(r) in ("ランク", "DC")]
        elif md != "すべて":
            rows = [r for r in rows if mode_of(r) == md]
        ov = self.v_order.get()
        if ov != "すべて":
            rows = [r for r in rows if order_of(r) == ("" if ov == "不明" else ov)]
        tv = self.v_turn.get()
        if tv != "すべて":
            rows = [r for r in rows if turn_of(r) == ("" if tv == "不明" else tv)]
        k = self.v_kind.get()
        if k == "対戦だけ":
            rows = [r for r in rows if not is_replay(r)]
        elif k in ("リプレイだけ", "トレーニングだけ"):
            rows = [r for r in rows if kind_of(r) == k[:-2]]
        d = self.v_deck.get()
        if d != "すべて":
            rows = [r for r in rows if (r.get("デッキ") or "（なし）") == d]
        o = self.v_opp.get()
        if o != "すべて":
            rows = [r for r in rows if ((r.get("相手デッキ") or "").strip() or "（なし）") == o]
        sp = getattr(self, "sp_filter", None)
        if sp:
            def hit(r):
                if sp[1] == "lose_first":  # コイントスに負けたのに先攻
                    return order_of(r) == "先攻" and turn_of(r) == "負け"
                if sp[1] == "win_second":  # コイントスに勝ったのに後攻
                    return order_of(r) == "後攻" and turn_of(r) == "勝ち"
                return False
            rows = [r for r in rows if (hit(r) if sp[0] == "only" else not hit(r))]
        return rows

    def set_sp_filter(self, mode_, key):
        """「内○回」の試合を取り除く／抽出する（もう一度押すと元にもどす）"""
        self.sp_filter = None if getattr(self, "sp_filter", None) == (mode_, key) else (mode_, key)
        self.refresh()

    def refresh(self):
        self.rows = read_results()
        for i, r in enumerate(self.rows):
            r["_i"] = i
        decks = sorted({r.get("デッキ") or "（なし）" for r in self.rows})
        self.cb_deck.config(values=["すべて"] + decks)
        if self.v_deck.get() not in ["すべて"] + decks:
            self.v_deck.set("すべて")
        used = {(r.get("相手デッキ") or "").strip() for r in self.rows}
        opps = [n for n in opp_names({}, self.rows) if n in used]  # 記録にある相手だけ（Tier順）
        if any(not (r.get("相手デッキ") or "").strip() for r in self.rows if not is_replay(r)):
            opps = opps + ["（なし）"]
        self.cb_opp.config(values=["すべて"] + opps)
        if getattr(self, "cb_set_opp", None) is not None:
            self.cb_set_opp.config(values=["（なし）"] + opp_names(self.app.conf, self.rows))
        if getattr(self, "cb_set_deck", None) is not None:
            dl = list(self.app.conf.get("decks", []))
            dl += [d for d in decks if d != "（なし）" and d not in dl]
            self.cb_set_deck.config(values=["（なし）"] + dl)
        if self.v_opp.get() not in ["すべて"] + opps:
            self.v_opp.set("すべて")
        self.view = self.filtered(self.rows)
        self.show_ht_analysis(self.view)
        if self.ht_pick and self.v_ht_an.get():  # 分析の表で選んだ誘発があった試合だけ
            self.view = [r for r in self.view if self.ht_pick in ht_tags(r)]
        cols_ = list(self.tree["columns"])  # 「アーカイブも表示」のときだけ、アーカイブの列を出す
        hide_ = set() if self.v_show_arc.get() else {"arc"}
        if not self.app.conf.get("handtrap_tags") and not any((r.get("誘発") or "").strip() for r in self.rows):
            hide_.add("ht")  # 誘発タグを使っていない人には誘発の列を出さない
        self.tree["displaycolumns"] = [c for c in cols_ if c not in hide_]
        self.update_summary(self.view)
        self.tree.delete(*self.tree.get_children())
        for r in reversed(self.view):
            res = "アーカイブ" if is_archived(r) else (kind_of(r) if is_replay(r) else r.get("結果", "?"))
            mark = result_mark(r)
            self.tree.insert("", "end", iid=str(r["_i"]), tags=(res,),
                             values=(no_text(r).replace("No.", ""), "✓" if is_archived(r) else "", r.get("日付", ""), r.get("時刻", ""), mode_mark(r), coin_mark(r), order_of(r), mark, r.get("試合時間", ""),
                                     r.get("デッキ", ""), r.get("相手デッキ", ""), "📝" if (r.get("メモ") or "").strip() else "", r.get("動画", ""),
                                     "・".join(HT_OLD.get(t, t) for t in (r.get("誘発") or "").split("・") if t)))
        self.fit_ht_col()
        self.draw_streak()

    def fit_ht_col(self):
        """誘発の列のはばを、いちばん長いものに合わせる（見切れないように）"""
        try:
            import tkinter.font as tkfont
            try:
                f = tkfont.nametofont(ttk.Style().lookup("Treeview", "font") or "TkDefaultFont")
            except Exception:
                f = tkfont.nametofont("TkDefaultFont")
            w = f.measure("誘発") + 24
            for iid in self.tree.get_children():
                w = max(w, f.measure(self.tree.set(iid, "ht")) + 16)
            self.tree.column("ht", width=min(w, 900))
        except Exception:
            pass

    def update_summary(self, rows, picked=False):
        """上のまとめ（勝率・コイン・先攻後攻など）を rows で計算して出す。picked=True は一覧で選んだ試合"""
        games = [r for r in rows if not is_replay(r)]  # 勝率に数える試合（リプレイ・トレモ以外）
        w, l, d, rate = tally(games)
        # 連勝・連敗
        streak = ""
        if games:
            last = games[-1].get("結果")
            n = 0
            for r in reversed(games):
                if r.get("結果") != last:
                    break
                n += 1
            if last in ("勝ち", "負け") and n >= 2:
                streak = f"　　{'🔥' if last == '勝ち' else '💧'} {n}連{'勝' if last == '勝ち' else '敗'}中"
        self.lbl_big.config(text=(f"選んだ{len(rows)}件の成績　" if picked else "") + f"対戦 {len(games)}試合　{w}勝 {l}敗" + (f" {d}分" if d else "") + f"　勝率 {rate}{streak}")

        # 内訳（1行ずつ）
        for c in self.stats_tbl.winfo_children():
            c.destroy()
        out = []

        def wl(rs):
            ww, ll, dd, rr_ = tally(rs)
            return ww, ll, dd, rr_

        md_ = self.v_mode.get()
        show = {"すべて": ("ランク", "DC", "ランク＆DC"),  # 何も選んでいないときは、ランク・DCだけ
                "ランク＆DC": ("ランク", "DC", "ランク＆DC"), "ランク": ("ランク",), "DC": ("DC",), "イベント": ("イベント",),
                "ルームマッチ": ("ルームマッチ",), "その他": ("その他",)}.get(md_, ())  # 選んだモードのぶんだけ出す
        for k in ("ランク", "DC", "ランク＆DC", "イベント", "ルームマッチ", "その他"):
            if k not in show:
                continue
            if k == "ランク＆DC":  # ランクとDCを合わせた成績
                rs = [r for r in games if mode_of(r) in ("ランク", "DC")]
                icon = "🏆🎖"
            else:
                rs = [r for r in games if mode_of(r) == k]
                icon = MODE_ICON[k]
            if rs or k not in ("その他", "イベント", "ルームマッチ") or md_ == k:  # ランク・DC・ランク＆DCは0戦でもいつも出す
                ww, ll, dd, rr_ = wl(rs)
                out.append(f"{icon} {k} {len(rs)}戦 {ww}勝 {ll}敗" + (f" {dd}分" if dd else "") + f"（勝率 {rr_}）")
        cw = [r for r in games if turn_of(r) == "勝ち"]
        cl = [r for r in games if turn_of(r) == "負け"]
        n_c = len(cw) + len(cl)
        crate = f"{len(cw) / n_c * 100:.0f}%" if n_c else "-"
        out.append(f"🪙 コイン勝率 {crate}　コイン勝ち {len(cw)}試合　コイン負け {len(cl)}試合")
        fo = [r for r in games if order_of(r) == "先攻"]
        so = [r for r in games if order_of(r) == "後攻"]
        a = wl(fo)
        b = wl(so)
        lf_ = sum(1 for r in fo if turn_of(r) == "負け")  # コイントスに負けたのに先攻（相手が後攻を選んだ）
        ws_ = sum(1 for r in so if turn_of(r) == "勝ち")  # コイントスに勝ったのに後攻（自分で後攻を選んだ）
        out.append((f"⏫ 先攻 {len(fo)}試合（{a[0]}勝 {a[1]}敗）勝率 {a[3]}", "lose_first", f"内コイン負けで先攻 {lf_}回"))
        out.append((f"⏬ 後攻 {len(so)}試合（{b[0]}勝 {b[1]}敗）勝率 {b[3]}", "win_second", f"内コイン勝ちで後攻 {ws_}回"))
        # （自分のデッキ別・相手のデッキ別の行は出さない。上の「デッキ」「相手」で絞りこめば見られる）
        if len(games) > 20:
            ww, ll, dd, rr_ = wl(games[-20:])
            out.append(f"🕒 直近20戦 {ww}勝 {ll}敗（勝率 {rr_}）")
        for item in out:
            text, key, right = item if isinstance(item, tuple) else (item, None, "")
            f_ = tk.Frame(self.stats_tbl)
            f_.pack(anchor="w", fill="x")
            tk.Label(f_, text=text, font=("Yu Gothic UI", 11), anchor="w").pack(side="left")
            if key:  # 右側に「内○回」と、その試合を取り除く／抽出するボタン
                cur = getattr(self, "sp_filter", None)
                for mode_, lab_, on_lab in (("only", "抽出する", "✓抽出中"), ("exclude", "取り除く", "✓取り除き中")):
                    active = cur == (mode_, key)
                    tk.Button(f_, text=on_lab if active else lab_, font=("Yu Gothic UI", 8), padx=4, pady=0,
                              relief="sunken" if active else "raised", bg="#ffe9a8" if active else None,
                              command=lambda m=mode_, k=key: self.set_sp_filter(m, k)).pack(side="right", padx=(6, 0))
                tk.Label(f_, text=right, font=("Yu Gothic UI", 10), fg="#444").pack(side="right")

        nr = sum(1 for r in rows if kind_of(r) == "リプレイ")
        nt = sum(1 for r in rows if kind_of(r) == "トレーニング")
        extra = "　".join(x for x in [f"🎞 リプレイ {nr}本" if nr else "", f"🏋 トレモ {nt}回" if nt else ""] if x)
        self.lbl_small.config(text="")  # 「勝率に入れていない：リプレイ・トレモ」は出さない

    def select_all(self, event=None):
        """一覧に出ている試合を全部選ぶ"""
        items = self.tree.get_children()
        if items:
            self.tree.selection_set(items)
            self.tree.focus_set()
        return "break"

    def on_click_outside(self, event):
        """一覧の外（や一覧の空いているところ）をクリックしたら選択をやめる。ボタンなどを押したときはそのまま"""
        w_ = event.widget
        if isinstance(w_, (tk.Button, ttk.Button, ttk.Combobox, ttk.Scrollbar, tk.Scrollbar, tk.Checkbutton, tk.Entry)):
            return
        if w_ is self.tree:
            if self.tree.identify_row(event.y):
                return  # 試合の行をクリックしたときはふつうに選ぶ
            if self.tree.identify_region(event.x, event.y) in ("heading", "separator"):
                return
        if self.tree.selection():
            self.tree.selection_remove(*self.tree.selection())

    def on_pick(self, event=None):
        """一覧で2つ以上選んだら、選んだ試合だけで成績を出す"""
        sel = self.selected()
        if sel and focused_widget(self) not in (getattr(self, "cb_set_opp", None), getattr(self, "cb_set_deck", None)):
            ops = {(self.rows[i].get("相手デッキ") or "") for i in sel}
            self.v_set_opp.set(ops.pop() if len(ops) == 1 else "")  # 選んだ試合の相手を出す（ばらばらなら空）
            dks = {(self.rows[i].get("デッキ") or "") for i in sel}
            self.v_set_deck.set(dks.pop() if len(dks) == 1 else "")

        if len(sel) >= 2:
            self.update_summary([self.rows[i] for i in sorted(sel)], picked=True)
        else:
            self.update_summary(self.view)

    def draw_streak(self):
        self.cv.delete("all")
        W = max(100, self.cv.winfo_width())
        size, gap = 22, 4
        n = max(1, (W + gap) // (size + gap))
        items = [r for r in self.view if not is_replay(r)][-n:][::-1]  # 左が新しい
        for i, r in enumerate(items):
            x = i * (size + gap)
            col = self.COLORS.get(r.get("結果"), "#d0d4dc")
            self.cv.create_rectangle(x, 4, x + size, 4 + size, fill=col, outline="")
            t = {"勝ち": "○", "負け": "×", "引き分け": "△"}.get(r.get("結果"), "?")
            self.cv.create_text(x + size / 2, 4 + size / 2, text=t, fill="white", font=("Yu Gothic UI", 10, "bold"))
        if not items:
            self.cv.create_text(4, 16, text="まだ記録がありません（試合が終わると増えます）", anchor="w", fill="#888")

    def selected(self):
        """選んでいる試合（いちばん新しい戦績を読みなおしてから返す。
        戦績画面を開いているあいだに、ほかで書かれた記録やメモを古い中身で上書きしないように）"""
        nos = []
        for i in self.tree.selection():
            try:
                nos.append(row_key(self.rows[int(i)]))
            except (ValueError, IndexError):
                pass
        self.rows = read_results()
        for i, r in enumerate(self.rows):
            r["_i"] = i
        want = set(nos)
        return [i for i, r in enumerate(self.rows) if row_key(r) in want]

    def save_rows(self, keep_selection=True):
        # 選んでいた試合を覚えておく（通し番号で。書きなおしたあとも選んだままにする）
        keep_keys = set()
        if keep_selection:
            for i in self.tree.selection():  # （ここでは読みなおさない：今の変更が消えるので）
                try:
                    keep_keys.add(self.rows[int(i)].get("No") or row_key(self.rows[int(i)]))
                except (ValueError, IndexError):
                    pass
        clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in self.rows]
        write_results(clean)
        write_result_note(self.app.conf, clean)
        self.app.refresh_stats()
        self.refresh()
        if keep_keys:
            ids = [str(i) for i, r in enumerate(self.rows)
                   if (r.get("No") or row_key(r)) in keep_keys and self.tree.exists(str(i))]
            if ids:
                self.tree.selection_set(ids)
                self.tree.see(ids[0])

    def set_result(self, lab):
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        for i in sel:
            if lab in KIND_ICON:
                self.rows[i]["種類"] = lab
            else:
                self.rows[i]["結果"] = lab
                self.rows[i]["種類"] = "対戦"
        self.save_rows()

    def set_order(self, lab):
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        for i in sel:
            self.rows[i]["先後"] = lab
        self.save_rows()

    def set_turn(self, lab):
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        for i in sel:
            self.rows[i]["コイントス"] = lab
        self.save_rows()

    def set_mode(self, lab):
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        for i in sel:
            if lab in KIND_ICON:  # リプレイ・トレーニング
                self.rows[i]["種類"] = lab
            else:  # ランク・DC・その他 ＝ 対戦にもどす
                self.rows[i]["種類"] = "対戦"
                self.rows[i]["モード"] = lab
        self.save_rows()

    def open_memo(self):
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        open_memo_window(self, self.app, row_key(self.rows[sel[0]]))

    def apply_deck(self):
        """選んだ試合の自分のデッキを、そのまま変える"""
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        name = self.v_set_deck.get().strip()
        name = "" if name == "（なし）" else name
        if name and name not in self.app.conf.get("decks", []):  # 新しい名前はデッキの一覧にも登録
            self.app.conf.setdefault("decks", []).append(name)
            save_conf(self.app.conf)
            try:
                self.app.refresh_decks()
            except Exception:
                pass
        for i in sel:
            self.rows[i]["デッキ"] = name
        keep = [str(i) for i in sel]
        self.save_rows()
        try:  # 選んだままにしておく
            self.tree.selection_set([k for k in keep if self.tree.exists(k)])
        except Exception:
            pass

    def apply_opp(self):
        """選んだ試合の相手のデッキを、そのまま変える"""
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        name = self.v_set_opp.get().strip()
        name = "" if name == "（なし）" else name
        self.app.register_opp(name)
        for i in sel:
            self.rows[i]["相手デッキ"] = name
        keep = [str(i) for i in sel]
        self.save_rows()
        self.app.refresh_stats()
        try:  # 選んだままにしておく（続けて直せるように）
            self.tree.selection_set([k for k in keep if self.tree.exists(k)])
        except Exception:
            pass

    def set_deck(self, field="デッキ"):
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        opp = field == "相手デッキ"
        cur = self.rows[sel[0]].get(field, "")
        decks = opp_names(self.app.conf) if opp else list(self.app.conf.get("decks", []))
        dlg = tk.Toplevel(self)
        dlg.title("相手のデッキを変える" if opp else "デッキ名を変える")
        dlg.transient(self)
        dlg.resizable(False, False)
        tk.Label(dlg, text=f"選んだ {len(sel)} 試合の{'相手の' if opp else ''}デッキ：").pack(anchor="w", padx=12, pady=(12, 4))
        v = tk.StringVar(value=cur or "（なし）")
        cb = ttk.Combobox(dlg, textvariable=v, values=["（なし）"] + decks, width=30)
        cb.pack(padx=12)
        cb.focus_set()
        tk.Label(dlg, text="一覧から選ぶか、新しい名前を入れてください（新しい名前はデッキの一覧にも登録します）",
                 fg="#666").pack(anchor="w", padx=12, pady=(4, 0))
        result = {}

        def ok(*_):
            result["name"] = v.get().strip()
            dlg.destroy()

        bb = tk.Frame(dlg)
        bb.pack(fill="x", padx=12, pady=12)
        tk.Button(bb, text="キャンセル", command=dlg.destroy).pack(side="right")
        tk.Button(bb, text="OK", width=8, command=ok).pack(side="right", padx=6)
        dlg.bind("<Return>", ok)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()
        self.wait_window(dlg)
        if "name" not in result:
            return
        name = "" if result["name"] in ("", "（なし）") else result["name"]
        if opp:
            for i in sel:
                self.rows[i]["相手デッキ"] = name
            self.save_rows()
            self.app.refresh_opps()
            return
        if name and name not in decks:  # 新しい名前は一覧にも登録
            self.app.conf.setdefault("decks", []).append(name)
            save_conf(self.app.conf)
            try:
                self.app.refresh_decks()
            except Exception:
                pass
        for i in sel:
            self.rows[i]["デッキ"] = name
        self.save_rows()

    def on_autoclose(self):
        self.app.conf["results_autoclose"] = bool(self.v_autoclose.get())
        save_conf(self.app.conf)
        self._seen_front = True  # 今は戦績画面を見ているので

    def watch_front(self):
        """「ほかをクリックしたら閉じる」：ゲームやメイン画面など、戦績画面の外が前に出たら閉じる。
        戦績画面から開いたメモ・最終盤面・確認の窓は「外」に数えない"""
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            if IS_WIN and self.v_autoclose.get():
                fg = user32.GetForegroundWindow()
                me = int(self.wm_frame(), 16)
                main = int(self.app.root.wm_frame(), 16)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
                if fg == me:
                    self._seen_front = True
                elif self._seen_front and fg and (pid.value != os.getpid() or fg == main):
                    self.destroy()  # 外が前に出た → 閉じる
                    return
                elif fg and pid.value == os.getpid() and fg != main:
                    self._seen_front = True  # メモの窓など、戦績画面から開いた窓
        except Exception:
            pass
        self.after(300, self.watch_front)

    def toggle_archive(self):
        """選んだ試合をアーカイブする（ぜんぶアーカイブ済みなら戻す）"""
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        back = all(is_archived(self.rows[i]) for i in sel)
        for i in sel:
            self.rows[i]["アーカイブ"] = "" if back else "1"
        self.save_rows(keep_selection=back or self.v_show_arc.get())
        self.app.sub.config(text=f"📦 {len(sel)}試合を" + ("アーカイブから戻しました" if back else "アーカイブしました（「アーカイブも表示」で見られます）"))

    def delete_rows(self):
        sel = self.selected()
        if not sel:
            return
        if not messagebox.askyesno(APP_NAME, f"{len(sel)}試合の記録を消しますか？（動画は消しません）", parent=self):
            return
        for i in sorted(sel, reverse=True):
            self.rows.pop(i)
        self.save_rows(keep_selection=False)

    def delete_videos(self):
        """選んだ試合の動画をごみ箱へ移す（戦績の記録は残す）"""
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        d_ = self.app.conf.get("save_dir", "")
        targets = []
        for i in sel:
            name = self.rows[i].get("動画", "")
            p_ = os.path.join(d_, name) if name else ""
            if p_ and os.path.exists(p_):
                targets.append((i, p_))
        if not targets:
            messagebox.showinfo(APP_NAME, "選んだ試合の動画は見つかりませんでした（もう消してあるかもしれません）。", parent=self)
            return
        mb = sum(os.path.getsize(p_) for _, p_ in targets) / 1024 / 1024
        if not messagebox.askyesno(APP_NAME, f"選んだ {len(targets)} 試合の動画（合計 {mb:,.0f} MB）をごみ箱へ移しますか？\n\n"
                                             "戦績の記録（勝ち負けなど）は残ります。ごみ箱から戻すこともできます。", parent=self):
            return
        ok = 0
        for i, p_ in targets:
            if to_recycle_bin(p_):
                self.rows[i]["動画"] = ""
                ok += 1
                log(f"動画をごみ箱へ移しました: {p_}")
            else:
                log(f"動画をごみ箱へ移せませんでした: {p_}")
        self.save_rows()
        if ok < len(targets):
            messagebox.showwarning(APP_NAME, f"{len(targets) - ok} 試合の動画を消せませんでした（再生中かもしれません）。", parent=self)

    def open_board(self):
        sel = self.selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から試合を選んでください。", parent=self)
            return
        show_board_window(self, self.app.conf, self.rows[sel[0]])

    def open_video(self):
        sel = self.selected()
        if not sel:
            return
        name = self.rows[sel[0]].get("動画", "")
        path = os.path.join(self.app.conf.get("save_dir", ""), name)
        if name and os.path.exists(path) and IS_WIN:
            os.startfile(path)
        else:
            messagebox.showinfo(APP_NAME, "動画が見つかりません（消したか、保存先を変えたかもしれません）。", parent=self)


# ------------------------------------------------------------ メイン画面
class App:
    def __init__(self, minimized=False):
        first_run = not os.path.exists(CONF_PATH)
        self.conf = load_conf()
        if first_run and self.conf.get("autostart") and IS_WIN:
            # 初めて開いたとき：初期設定どおり、PC起動時に立ち上がるようにする
            if not set_autostart(True):
                self.conf["autostart"] = False
            save_conf(self.conf)
        self.bundled = load_bundled_signals(self.conf)
        self.inbox = queue.Queue()
        self.root = tk.Tk()
        self.root.title("マスターデュエル 自動録画")
        self._infocus = set()  # 今カーソルがある入力欄（ここには「選択してください」などを出さない）
        set_fonts(self.root)
        self.rec_since = None
        self.rec_manual = False
        self.last_state = None
        self.build()
        self.refresh_tpls()
        self.refresh_stats()
        self.fit_window()
        self.conf["compact"] = False  # 開いたときはいつも大きい状態
        self.autodeck = AutoDeck(self)  # 試合中に場のカードを見て、デッキを判別する
        self.autodeck.start()
        self.opp_auto = None  # 自動判別で「今の相手」に入れた名前（手で入れた・選んだときはそちらを優先）

        def load_decks():
            fetch_decks()  # 配る人のデッキの画像を取ってくる（配る人のパソコンでは何もしない）
            DECK_DB.load()
        threading.Thread(target=load_decks, daemon=True).start()
        self.watcher = Watcher(self)
        self.watcher.start()
        self.root.after(15000, self.start_update_check)  # 起動して少ししたら、新しい版がないか見に行く
        self.root.after(6 * 3600 * 1000, self.periodic_update_check)
        self.hotkey = HotkeyThread(self.inbox)
        self.hotkey.start()
        self.root.protocol("WM_DELETE_WINDOW", self.on_x)
        self.root.after(200, self.poll)
        self.start_hidden = minimized
        self.tray = Tray(self)
        self.tray_ready = False
        if minimized:
            self.root.withdraw()  # PC起動時など：はじめから画面を出さずにタスクトレイで待つ
            self.root.after(8000, self._tray_fallback)

    def _tray_fallback(self):
        """タスクトレイのアイコンが出せなかったときだけ、最小化でタスクバーに置く（どこからも開けなくならないように）"""
        if not self.tray_ready and self.root.state() == "withdrawn":
            self.root.iconify()

    # --- 画面づくり
    def build(self):
        r = self.root
        try:
            ico = make_icon()
            if ico:
                r.iconbitmap(default=ico)
        except Exception:
            pass
        top = tk.Frame(r, bg="#1f2430")
        top.pack(fill="x")
        self.status = tk.Label(top, text="起動中…", font=("Yu Gothic UI", 15, "bold"), fg="white", bg="#1f2430", anchor="w")
        self.status.pack(fill="x", padx=12, pady=(10, 0))
        self.sub = tk.Label(top, text="", font=("Yu Gothic UI", 9), fg="#b8c0d0", bg="#1f2430", anchor="w", justify="left")
        self.sub.pack(fill="x", padx=12, pady=(0, 10))
        tb = tk.Frame(top, bg="#1f2430")  # 右上のボタン
        tb.place(relx=1.0, x=-10, y=10, anchor="ne")
        self._tb = tb
        sty = dict(relief="flat", bg="#343b4d", fg="white", activebackground="#4a5268", activeforeground="white",
                   font=("Yu Gothic UI", 9), padx=8)
        self.btn_compact = tk.Button(tb, text="▣ 小さく", command=self.toggle_compact, **sty)
        self.btn_compact.pack(side="left")
        self.btn_top_results = tk.Button(tb, text="📊 戦績", command=self.show_results, **sty)  # 小さくしたときだけ出す
        self._top = top

        rf = tk.LabelFrame(r, text=" 戦績 ")
        self._rf = rf
        rf.pack(fill="x", padx=10, pady=(8, 0))
        sf_ = tk.Frame(rf)
        sf_.pack(fill="x", padx=8, pady=(4, 2))
        self.lbl_count = {}
        self.lbl_detail = {}
        for i, (key, lab) in enumerate((("rank", "ランク"), ("dc", "DC"))):
            l_ = tk.Label(sf_, text="", font=("Yu Gothic UI", 11, "bold"), anchor="w", cursor="hand2")
            l_.grid(row=i * 2, column=0, sticky="w")
            l_.bind("<Button-1>", lambda e: self.show_results())
            self.lbl_count[key] = l_
            tk.Button(sf_, text="リセット", command=lambda k=key: self.reset_count(k)).grid(row=i * 2, column=1, sticky="e", padx=(10, 0), pady=1)
            d_ = tk.Label(sf_, text="", font=("Yu Gothic UI", 9), fg="#555", anchor="w", cursor="hand2")
            d_.grid(row=i * 2 + 1, column=0, columnspan=2, sticky="w", padx=(18, 0), pady=(0, 3))
            d_.bind("<Button-1>", lambda e: self.show_results())
            self.lbl_detail[key] = d_
        self.lbl_stats = tk.Label(sf_, text="", anchor="w", fg="#444", cursor="hand2")
        # （直前の試合は下の「直前の試合」の欄に出す）
        sf_.columnconfigure(0, weight=1)  # リセットのボタンをいちばん右に寄せる
        self.lbl_stats.bind("<Button-1>", lambda e: self.show_results())
        rr = tk.Frame(rf)
        rr.pack(fill="x", padx=6, pady=(0, 6))
        if "decks" not in self.conf:  # はじめて：今のデッキ名と戦績に出てくるデッキ名で一覧を作る
            names = []
            for n in [self.conf.get("deck", "")] + [r.get("デッキ", "") for r in read_results()]:
                n = (n or "").strip()
                if n and n not in names:
                    names.append(n)
            self.conf["decks"] = names
        for k_ in ("deck_rank", "deck_dc"):  # ランク用・DC用のデッキ（はじめは今のデッキ）
            if k_ not in self.conf:
                self.conf[k_] = self.conf.get("deck", "")
        save_conf(self.conf)
        self.deck_boxes = {}
        rows_ = [rr]
        rrd = tk.Frame(rf)
        rrd.pack(fill="x", padx=6, pady=(0, 6), after=rr)
        rows_.append(rrd)
        for frame_, (key_, lab_) in zip(rows_, (("deck_rank", "🏆 ランクのデッキ"), ("deck_dc", "🎖 DCのデッキ"))):
            tk.Label(frame_, text=lab_, width=14, anchor="w").pack(side="left")
            v_ = tk.StringVar(value=self.conf.get(key_, "") or DECK_PH)
            cb_ = ttk.Combobox(frame_, textvariable=v_, width=34)  # 一覧から選ぶか、そのまま打ちこむ
            cb_.pack(side="left", padx=4)
            cb_.bind("<<ComboboxSelected>>", lambda e, k=key_: (self.deck_ph(k), self.on_deck(k)))
            cb_.bind("<Return>", lambda e, k=key_: self.on_deck(k, register=True))
            cb_.bind("<FocusIn>", lambda e, k=key_, c=cb_: (self._infocus.add(c), self.deck_ph(k, focus=True)), add="+")
            cb_.bind("<FocusOut>", lambda e, k=key_, c=cb_: (self._infocus.discard(c), self.on_deck(k, register=True),
                                                            self.root.after(250, lambda: self.deck_ph(k))), add="+")
            v_.trace_add("write", lambda *a, k=key_: self.on_deck_typing(k))
            self.deck_boxes[key_] = (v_, cb_)
            self.deck_ph(key_)
            tk.Button(frame_, text="消す", command=lambda k=key_: self.del_deck(k)).pack(side="left")
        self.refresh_decks()
        tk.Button(rr, text="📊 戦績を見る", command=self.show_results).pack(side="right", padx=4)
        rr2 = tk.Frame(rf)
        rr2.pack(fill="x", padx=6, pady=(0, 6))
        self._rr2 = rr2
        self.cur_ht = []  # 今の試合の誘発タグ（試合が終わって結果を記録するときに、その試合につける）
        self.l_cur_ht, self.cur_ht_btns = self.make_ht_row(
            rf, "🏷 今の試合", self.toggle_cur_ht, "今の試合で見た（使われた）誘発を押す。試合が終わったらその試合に記録して、空にもどる")
        tk.Label(rr2, text="今のモード").pack(side="left")
        self.v_curmode = tk.StringVar(value="（まだ）")
        cbm = ttk.Combobox(rr2, textvariable=self.v_curmode, values=["（まだ）", "🏆 ランク", "🎖 DC", "🎪 イベント", "🏠 ルームマッチ", "🎲 その他", "🎞 リプレイ", "🏋 トレーニング"],
                           width=12, state="readonly")
        cbm.pack(side="left", padx=4)
        cbm.bind("<<ComboboxSelected>>", lambda e: self.on_curmode())
        tk.Label(rr2, text="  コイン").pack(side="left")
        self.v_coin = tk.StringVar(value="（まだ）")
        cbc = ttk.Combobox(rr2, textvariable=self.v_coin, values=["（まだ）", "🪙 勝ち", "🪙 負け"], width=7, state="readonly")
        cbc.pack(side="left", padx=4)
        cbc.bind("<<ComboboxSelected>>", lambda e: self.on_coin())
        tk.Label(rr2, text="  先後").pack(side="left")
        self.v_order = tk.StringVar(value="（まだ）")
        cbo = ttk.Combobox(rr2, textvariable=self.v_order, values=["（まだ）", "先攻", "後攻"], width=6, state="readonly")
        cbo.pack(side="left", padx=4)
        cbo.bind("<<ComboboxSelected>>", lambda e: self.on_order())
        self.lbl_cur_opp = tk.Label(rr2, text="  🆚 相手")  # 試合中かどうかで「今の相手」「直前の相手」にかわる
        self.lbl_cur_opp.pack(side="left")
        self.v_cur_opp = tk.StringVar(value="")
        self.cb_cur_opp = ttk.Combobox(rr2, textvariable=self.v_cur_opp, width=16)  # 一覧から選ぶか、そのまま打ちこむ
        self.cb_cur_opp.pack(side="left", padx=4)
        self.cb_cur_opp.bind("<<ComboboxSelected>>", lambda e: self.on_cur_opp())
        self.cb_cur_opp.bind("<Return>", lambda e: self.on_cur_opp())
        self.cb_cur_opp.bind("<FocusOut>", lambda e: (self._infocus.discard(self.cb_cur_opp), self.on_cur_opp(quiet=True),
                                                     self.root.after(250, self.opp_ph)))
        self.cb_cur_opp.bind("<FocusIn>", lambda e: (self._infocus.add(self.cb_cur_opp),
                                                    self.opp_ph(self.cb_cur_opp, focus=True)), add="+")
        self.cb_cur_opp.bind("<<ComboboxSelected>>", lambda e: self.opp_ph(self.cb_cur_opp), add="+")
        self.add_tip(self.cb_cur_opp, "試合中＝今の試合の相手（試合が終わったら記録）／試合のあと＝直前の試合の相手（選ぶと直す）")
        self.lbl_auto = tk.Label(rr2, text="", fg="#2060c0")  # 🤖 自動判別中… / 🤖 自動：〇〇
        self.lbl_auto.pack(side="left")
        self.add_tip(self.lbl_auto, "試合中に場のカードをときどき見て、相手（と、デッキを決めていないときは自分）のデッキを当てます。"
                                    "相手の欄に手で入れた・選んだときは、そちらを使います")
        self.btn_cur_memo = tk.Button(rr2, text="📝 メモ", command=self.open_cur_memo)
        self.btn_cur_memo.pack(side="left", padx=(6, 0))

        lf_last = tk.LabelFrame(r, text=" 直前の試合 ")
        self._lf_last = lf_last
        lf_last.pack(fill="x", padx=10, pady=(6, 0))
        self.lbl_last = tk.Label(lf_last, text="まだ記録がありません", font=("Yu Gothic UI", 10), anchor="w", justify="left",
                                 cursor="hand2")
        self.lbl_last.pack(fill="x", padx=8, pady=(4, 2))
        self.lbl_last.bind("<Configure>", lambda e: self.lbl_last.config(wraplength=max(200, e.width - 8)))  # 長いときは折り返す
        self.lbl_last.bind("<Button-1>", lambda e: self.show_results())
        l2 = tk.Frame(lf_last)  # 2行目：自分のデッキと、相手のデッキを選ぶ欄
        l2.pack(fill="x", padx=8, pady=(0, 4))
        tk.Label(l2, text="🃏", font=("Yu Gothic UI", 10)).pack(side="left")
        self.v_last_deck = tk.StringVar(value="")
        self.cb_last_deck = ttk.Combobox(l2, textvariable=self.v_last_deck, width=20)  # 直前の試合の自分のデッキ
        self.cb_last_deck.pack(side="left", padx=4)
        self.cb_last_deck.bind("<<ComboboxSelected>>", lambda e: self.on_last_deck())
        self.cb_last_deck.bind("<Return>", lambda e: self.on_last_deck())
        self.cb_last_deck.bind("<FocusOut>", lambda e: self.on_last_deck())
        self.add_tip(self.cb_last_deck, "直前の試合の自分のデッキ：選ぶとその試合に記録します")
        self.refresh_decks()
        self.lbl_opp = tk.Label(l2, text="🆚 相手", font=("Yu Gothic UI", 10))
        self.lbl_opp.pack(side="left", padx=(10, 0))
        self.v_opp = tk.StringVar(value="")
        self.cb_opp = ttk.Combobox(l2, textvariable=self.v_opp, width=24)  # 一覧から選ぶか、そのまま打ちこむ
        self.cb_opp.pack(side="left", padx=4)
        self.cb_opp.bind("<<ComboboxSelected>>", lambda e: self.on_opp())
        self.cb_opp.bind("<Return>", lambda e: self.on_opp())
        self.cb_opp.bind("<FocusOut>", lambda e: (self._infocus.discard(self.cb_opp), self.on_opp(quiet=True),
                                                 self.root.after(250, self.opp_ph)))
        self.cb_opp.bind("<FocusIn>", lambda e: (self._infocus.add(self.cb_opp), self.opp_ph(self.cb_opp, focus=True)), add="+")
        self.cb_opp.bind("<<ComboboxSelected>>", lambda e: self.opp_ph(self.cb_opp), add="+")
        self.add_tip(self.cb_opp, "直前の試合の相手のデッキ：選ぶとその試合に記録します")
        self.opp_done = ""  # 直前の試合に書いた名前（同じ名前を何度も書かない）
        self.link_cur_opp(True)  # 次の試合が始まるまでは、今の試合用の欄＝直前の試合用の欄
        self.refresh_opps()
        self.l_ht, self.ht_btns = self.make_ht_row(lf_last, "🏷 誘発", self.toggle_ht,
                                                   "直前の試合で見た（使われた）誘発を押す。もう一度押すと消える")
        lb_ = tk.Frame(lf_last)
        lb_.pack(fill="x", padx=6, pady=(0, 6))
        self._lb_last = lb_
        if self.conf.get("handtrap_tags"):
            self.l_ht.pack(fill="x", padx=8, pady=(0, 4), before=lb_)
        tk.Button(lb_, text="▶ 動画を見る", command=self.open_last_video).pack(side="left")
        tk.Button(lb_, text="🖼 最終盤面", command=self.show_last_board).pack(side="left", padx=(6, 0))
        self.btn_last_memo = tk.Button(lb_, text="📝 メモ", command=self.open_last_memo)
        self.btn_last_memo.pack(side="left", padx=(6, 0))
        tk.Button(lb_, text="直前の結果を直す", command=self.fix_last).pack(side="left", padx=6)

        row = tk.Frame(r)
        row.pack(fill="x", padx=10, pady=8)
        self.btn_rec = tk.Button(row, text="● 手動で録画（F8）", command=lambda: self.watcher.cmds.put(("toggle",)))
        self.btn_rec.pack(side="left")
        tk.Button(row, text="保存先を開く", command=self.open_dir).pack(side="left", padx=6)
        tk.Button(row, text="タスクバー用ショートカットを作る", command=self.on_shortcut).pack(side="left")
        gift = tk.Button(row, text="🎁", command=self.make_dist, width=3)
        gift.pack(side="left", padx=(6, 0))
        self.add_tip(gift, "配る用にまとめる")
        self.v_paused = tk.BooleanVar(value=self.conf.get("paused", False))
        tk.Button(row, text="終了", command=self.on_close).pack(side="right", padx=(6, 0))
        tk.Button(row, text="再起動", command=lambda: self.on_close(restart=True)).pack(side="right", padx=(6, 0))
        tk.Checkbutton(row, text="見張りを休む", variable=self.v_paused, command=self.on_pause).pack(side="right")

        self.sig_btn = tk.Button(r, text="", anchor="w", relief="groove", command=self.toggle_sig)
        self.sig_btn.pack(fill="x", padx=10, pady=(6, 0))
        lf = tk.LabelFrame(r, text=" 試合の合図（ここに登録した画面が出たら録画を始める／止める） ")
        self.sig_frame = lf
        self.conf["sig_collapsed"] = True  # ふだんは小さく（開いたときはいつもたたんだ状態）
        if not self.conf.get("sig_collapsed", True):
            lf.pack(fill="both", expand=True, padx=10, pady=4)
        self.tree = ttk.Treeview(lf, columns=("kind", "result", "name"), show="headings", height=5)
        self.tree.heading("kind", text="種類")
        self.tree.heading("result", text="勝敗・種類など")
        self.tree.heading("name", text="名前（ダブルクリックで画像を見る）")
        self.tree.column("kind", width=100, anchor="center")
        self.tree.column("result", width=80, anchor="center")
        self.tree.column("name", width=280)
        self.tree.bind("<Double-1>", self.show_tpl_image)
        self.tree.pack(fill="both", expand=True, padx=6, pady=4)
        b = tk.Frame(lf)
        b.pack(fill="x", padx=6, pady=(0, 6))
        tk.Button(b, text="画像から登録", command=self.from_file).pack(side="left")
        tk.Button(b, text="🃏 盤面のマスを確認", command=lambda: ZoneCheckWindow(self)).pack(side="left", padx=(6, 0))
        tk.Button(b, text="消す", command=self.delete_tpl).pack(side="right")
        tk.Label(lf, text="Steamの F12 で撮ったスクショからも登録できます。",
                 fg="#555", justify="left").pack(anchor="w", padx=6, pady=(0, 4))
        th = tk.Frame(lf)
        th.pack(fill="x", padx=6, pady=(0, 4))
        tk.Label(th, text="合図のきびしさ").pack(side="left")
        self.v_thr = tk.DoubleVar(value=self.conf["threshold"])
        thr_scale = tk.Scale(th, from_=0.5, to=0.98, resolution=0.01, orient="horizontal", variable=self.v_thr,
                             length=200, showvalue=True)
        thr_scale.pack(side="left", padx=4)
        thr_scale.bind("<ButtonRelease-1>", lambda e: self.apply_settings(quiet=True))
        tk.Label(th, text="（高いほど、よく似ていないと反応しない）", fg="#555").pack(side="left")

        sf = tk.LabelFrame(r, text=" 設定 ")
        sf.pack(fill="x", padx=10, pady=6)
        g = tk.Frame(sf)
        g.pack(fill="x", padx=6, pady=4)
        tk.Label(g, text="保存先").grid(row=0, column=0, sticky="w")
        self.v_dir = tk.StringVar(value=self.conf["save_dir"])
        tk.Entry(g, textvariable=self.v_dir, width=40).grid(row=0, column=1, columnspan=3, sticky="we", padx=4)
        tk.Button(g, text="…", command=self.pick_dir).grid(row=0, column=4)

        tk.Label(g, text="なめらかさ").grid(row=1, column=0, sticky="w", pady=3)
        f1 = tk.Frame(g)
        f1.grid(row=1, column=1, sticky="w", padx=4)
        self.v_fps = tk.StringVar(value=str(self.conf["fps"]))
        ttk.Combobox(f1, textvariable=self.v_fps, values=["30", "60"], width=5, state="readonly").pack(side="left")
        tk.Label(f1, text="fps").pack(side="left", padx=(4, 0))
        tk.Label(g, text="撮り方").grid(row=1, column=2, sticky="e", padx=(16, 0))
        self.v_cap = tk.StringVar(value=CAP_LABELS.get(self.conf.get("capture", "window"), CAP_LABELS["window"]))
        ttk.Combobox(g, textvariable=self.v_cap, values=list(CAP_LABELS.values()), width=22, state="readonly").grid(row=1, column=3, sticky="w", padx=4)

        tk.Label(g, text="終わってから").grid(row=2, column=0, sticky="w", pady=3)
        f2 = tk.Frame(g)
        f2.grid(row=2, column=1, sticky="w", padx=4)
        self.v_after = tk.StringVar(value=str(self.conf["after_end_sec"]))
        tk.Spinbox(f2, from_=0, to=30, textvariable=self.v_after, width=5).pack(side="left")
        tk.Label(f2, text="秒 録って止める").pack(side="left", padx=(4, 0))
        tk.Label(g, text="最長").grid(row=2, column=2, sticky="e", padx=(16, 0))
        f3 = tk.Frame(g)
        f3.grid(row=2, column=3, sticky="w", padx=4)
        self.v_max = tk.StringVar(value=str(self.conf["max_minutes"]))
        tk.Spinbox(f3, from_=5, to=240, textvariable=self.v_max, width=5).pack(side="left")
        tk.Label(f3, text="分").pack(side="left", padx=(4, 0))

        tk.Label(g, text="保存先の上限").grid(row=3, column=0, sticky="w", pady=3)
        f4 = tk.Frame(g)
        f4.grid(row=3, column=1, columnspan=3, sticky="w", padx=4)
        mg = self.conf.get("max_gb", 0) or 0
        self.v_max_gb = tk.StringVar(value="" if not mg else (str(int(mg)) if float(mg).is_integer() else str(mg)))
        tk.Entry(f4, textvariable=self.v_max_gb, width=6).pack(side="left")
        tk.Label(f4, text="GB（空なら上限なし。こえたら古い動画から消す）", fg="#555").pack(side="left", padx=(4, 0))


        g.columnconfigure(3, weight=1)

        c = tk.Frame(sf)
        c.pack(fill="x", padx=6, pady=(0, 6))
        self.v_audio = tk.BooleanVar(value=self.conf.get("audio", True))
        tk.Checkbutton(c, text="PCの音も録る", variable=self.v_audio).pack(side="left")
        self.v_one = tk.BooleanVar(value=self.conf.get("one_match_only", False))
        tk.Checkbutton(c, text="1試合録って停止", variable=self.v_one).pack(side="left", padx=8)
        self.v_auto = tk.BooleanVar(value=self.conf.get("autostart", False))
        tk.Checkbutton(c, text="PC起動時に自動で立ち上げる", variable=self.v_auto, command=self.on_autostart).pack(side="left")
        c2 = tk.Frame(sf)
        c2.pack(fill="x", padx=6, pady=(0, 6))
        # チェックを入れると「録画しない」（中の設定は rec_replay / rec_training ＝録画する、のまま）
        self.v_no_video = tk.BooleanVar(value=self.conf.get("no_video", False))
        tk.Checkbutton(c2, text="🎬 録画しない（戦績だけ記録）", variable=self.v_no_video,
                       command=lambda: self.apply_settings(quiet=True)).pack(side="left")
        self.v_ht = tk.BooleanVar(value=bool(self.conf.get("handtrap_tags", False)))
        tk.Checkbutton(c2, text="🏷 誘発タグを使う", variable=self.v_ht,
                       command=self.on_ht_toggle).pack(side="left", padx=(16, 0))
        c3 = tk.Frame(sf)  # モードごとに「録画しない」
        c3.pack(fill="x", padx=6, pady=(0, 6))
        self.v_no_rank = tk.BooleanVar(value=not self.conf.get("rec_rank", True))
        tk.Checkbutton(c3, text="🏆 ランクは録画しない", variable=self.v_no_rank,
                       command=lambda: self.apply_settings(quiet=True)).pack(side="left")
        self.v_no_dc = tk.BooleanVar(value=not self.conf.get("rec_dc", True))
        tk.Checkbutton(c3, text="🎖 DCは録画しない", variable=self.v_no_dc,
                       command=lambda: self.apply_settings(quiet=True)).pack(side="left", padx=(16, 0))
        self.v_no_replay = tk.BooleanVar(value=not self.conf.get("rec_replay", True))
        tk.Checkbutton(c3, text="🎞 リプレイは録画しない", variable=self.v_no_replay,
                       command=lambda: self.apply_settings(quiet=True)).pack(side="left", padx=(16, 0))
        self.v_no_training = tk.BooleanVar(value=not self.conf.get("rec_training", True))
        tk.Checkbutton(c3, text="🏋 トレモは録画しない", variable=self.v_no_training,
                       command=lambda: self.apply_settings(quiet=True)).pack(side="left", padx=(16, 0))
        tk.Button(sf, text="設定を保存", command=self.apply_settings).pack(anchor="e", padx=6, pady=(0, 6))

    # --- 合図の一覧
    def refresh_tpls(self):
        if getattr(self, "sig_btn", None) is not None:
            self.update_sig_btn()
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(self.conf.get("templates", [])):
            self.tree.insert("", "end", iid=str(i),
                             values=({"replay": "◇ リプレイ判断", "training": "◇ トレモ判断"}.get(e.get("result")) if e["kind"] == "start" and e.get("result") in ("replay", "training") else
                                     {"start": "▶ 開始", "mode": "◆ モード", "turn": "◇ コイン", "order": "◇ 先後", "final": "◇ 決まり手"}.get(e["kind"], "■ 終わり"),
                                     {"replay": "🎞 リプレイ", "training": "🏋 トレーニング"}.get(e.get("result"), "（対戦）")
                                     if e["kind"] == "start" else
                                     (lambda m: f"{MODE_ICON[m]} {m}")(MODE_LABEL.get(e.get("result"), "その他"))
                                     if e["kind"] == "mode" else
                                     "🪙 " + TURN_LABEL.get(e.get("result"), "?") if e["kind"] == "turn" else
                                     ORDER_LABEL.get(e.get("result"), "?") if e["kind"] == "order" else
                                     "⚔ ファイナルブロー" if e["kind"] == "final" else
                                     {"win": "⭕ 勝ち", "lose": "❌ 負け", "draw": "△ 引分", "replay": "🎞 リプレイ", "training": "🏋 トレーニング"}.get(e.get("result"), "（なし）"),
                                     e.get("name", "")))

    def show_tpl_image(self, ev=None):
        sel = self.tree.selection()
        if sel and IS_WIN:
            try:
                os.startfile(os.path.join(TPL_DIR, self.conf["templates"][int(sel[0])]["file"]))
            except Exception:
                pass

    def cycle_tpl_result(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(APP_NAME, "一覧から合図を選んでから押してください。")
            return
        e = self.conf["templates"][int(sel[0])]
        if e["kind"] == "start":
            order = [None, "replay", "training"]  # 開始の合図：対戦／リプレイ再生開始／トレーニング開始
        elif e["kind"] == "mode":
            order = ["rank", "dc", "other"]
        elif e["kind"] == "order":
            order = ["first", "second"]
        elif e["kind"] == "final":
            return  # 切りかえるものはない
        elif e["kind"] == "turn":
            order = ["win", "lose"]
        else:
            order = [None, "win", "lose", "draw", "replay", "training"]
        if e.get("result") not in order:
            e["result"] = None
        e["result"] = order[(order.index(e.get("result")) + 1) % len(order)]
        save_conf(self.conf)
        self.refresh_tpls()
        self.tree.selection_set(sel[0])
        self.watcher.cmds.put(("reload",))

    # --- 戦績
    def refresh_stats(self):
        w = getattr(self, "results_win", None)
        if w is not None:
            try:
                if w.winfo_exists():
                    w.refresh()
            except Exception:
                pass
        rows = read_results()
        for mlab, key in (("ランク", "rank"), ("DC", "dc")):  # トレモ・リプレイ・その他は数えない
            since = self.conf.get(f"count_since_{key}") or ""
            g = [r for r in rows if not is_replay(r) and not is_archived(r) and mode_of(r) == mlab
                 and (not since or stamp_of(r) >= since)]
            when = f"{since[5:16].replace('-', '/')}から" if since else "ぜんぶ"
            if key in getattr(self, "lbl_count", {}):
                self.lbl_count[key].config(text=f"{MODE_ICON[mlab]} {mlab} {tally_text(g)}（{when}）")
            if key in getattr(self, "lbl_detail", {}):
                cw = sum(1 for r in g if turn_of(r) == "勝ち")
                nc = sum(1 for r in g if turn_of(r))
                nf = sum(1 for r in g if order_of(r) == "先攻")
                no = sum(1 for r in g if order_of(r))

                def pc(a, b):
                    return f"{a / b * 100:.0f}%（{a}/{b}）" if b else "-"
                self.lbl_detail[key].config(text=f"🪙 コイン勝率 {pc(cw, nc)}　⏫ 先攻率 {pc(nf, no)}　⏬ 後攻率 {pc(no - nf, no)}")
        self.lbl_stats.config(text="")
        if getattr(self, "lbl_last", None) is not None:
            if rows:
                r_ = rows[-1]
                parts = [f"{no_text(r_)}　{r_.get('日付', '')[5:].replace('-', '/')} {r_.get('時刻', '')}".strip("　")]
                if mode_mark(r_) and not is_replay(r_):
                    parts.append(mode_mark(r_))
                parts.append(result_mark(r_))
                if turn_of(r_):
                    parts.append(f"🪙 コイン{turn_of(r_)}")
                if order_of(r_):
                    parts.append(("⏫ " if order_of(r_) == "先攻" else "⏬ ") + order_of(r_))
                if r_.get("試合時間"):
                    parts.append(f"⏱ {r_.get('試合時間')}")
                self.lbl_last.config(text="　".join(parts))
                changed = row_key(r_) != getattr(self, "last_key", None)  # 直前の試合が新しい試合に変わった
                if changed:
                    self.last_key = row_key(r_)
                fw = focused_widget(self.root)
                if changed or fw is not self.cb_last_deck:
                    self.v_last_deck.set(r_.get("デッキ", "") or "")
                self.btn_last_memo.config(text="📝 メモ ✓" if (r_.get("メモ") or "").strip() else "📝 メモ")
                self.show_ht(r_)
                if changed or fw not in (self.cb_opp, self.cb_cur_opp):
                    self.v_opp.set(r_.get("相手デッキ", "") or "")  # 直前の試合の相手を出しておく
                    self.opp_done = self.opp_val(self.v_opp)
                    self.root.after(10, self.opp_ph)
                if changed and fw in (self.cb_opp, self.cb_last_deck, self.cb_cur_opp):
                    self.root.focus_set()  # 打ちかけの文字を新しい試合のほうに書かないように
            else:
                self.lbl_last.config(text="まだ記録がありません")

    def show_last_board(self):
        """直前の試合の、動画の終わり5秒前の画面を見る"""
        rows = read_results()
        if not rows:
            messagebox.showinfo(APP_NAME, "まだ記録がありません。")
            return
        show_board_window(self.root, self.conf, rows[-1])

    def open_last_video(self):
        rows = read_results()
        name = rows[-1].get("動画", "") if rows else ""
        path = os.path.join(self.conf.get("save_dir", ""), name)
        if name and os.path.exists(path) and IS_WIN:
            os.startfile(path)
        else:
            messagebox.showinfo(APP_NAME, "直前の試合の動画が見つかりません。")

    def reset_count(self, which):
        lab = MODE_LABEL[which]
        if not messagebox.askyesno(APP_NAME, f"{lab}の勝ち負けのカウントを0にもどしますか？\n\n"
                                             "（今までの記録や動画は消えません。戦績の画面では今まで通り全部見られます）"):
            return
        self.conf[f"count_since_{which}"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_conf(self.conf)
        log(f"{lab}のカウントをリセットしました")
        self.refresh_stats()

    def on_order(self):
        key = {v: k for k, v in ORDER_LABEL.items()}.get(self.v_order.get())
        self.watcher.cmds.put(("set_order", key))

    def on_coin(self):
        lab = self.v_coin.get().split(" ")[-1]
        key = {v: k for k, v in TURN_LABEL.items()}.get(lab)
        self.watcher.cmds.put(("set_coin", key))

    def on_curmode(self):
        lab = self.v_curmode.get().split(" ")[-1]
        key = {"リプレイ": "replay", "トレーニング": "training"}.get(lab) or {v: k for k, v in MODE_LABEL.items()}.get(lab)
        self.watcher.cmds.put(("set_mode", key))

    def show_results(self):
        w = getattr(self, "results_win", None)
        if w is not None and w.winfo_exists():
            w.refresh()
            w.deiconify()
            w.lift()
            w.focus_force()
            return
        self.results_win = ResultsWindow(self)

    def refresh_opps(self):
        for cb_ in (getattr(self, "cb_opp", None), getattr(self, "cb_cur_opp", None)):
            if cb_ is not None:
                cb_.config(values=opp_names(self.conf))

    def commit_last_edits(self):
        """直前の試合の欄に打ちかけの文字があれば、その試合（新しい試合が増える前の）に記録する"""
        try:
            rows = read_results()
            tgt = find_row(rows, getattr(self, "last_key", None))
            if tgt is None:
                return
            opp = self.opp_val(self.v_opp)
            deck = self.v_last_deck.get().strip()
            deck = "" if deck == "（なし）" else deck
            ch = False
            if opp and opp != self.opp_done and opp != (tgt.get("相手デッキ") or ""):
                self.register_opp(opp)
                tgt["相手デッキ"] = opp
                ch = True
            if deck and deck != (tgt.get("デッキ") or ""):
                if deck not in self.conf.setdefault("decks", []):
                    self.conf["decks"].append(deck)
                    save_conf(self.conf)
                    self.refresh_decks()
                tgt["デッキ"] = deck
                ch = True
            if ch:
                write_results(rows)
                write_result_note(self.conf, rows)
                log("直前の試合の欄に打ちかけていた名前を、その試合に記録しました")
        except Exception:
            log("直前の試合の欄の記録でエラー: " + traceback.format_exc())

    def on_opp(self, quiet=False):
        """直前の試合の相手のデッキを記録"""
        name = self.opp_val(self.v_opp)
        self.register_opp(name)
        if name == self.opp_done:
            return
        rows = read_results()
        if not rows or not name:
            return
        tgt = find_row(rows, getattr(self, "last_key", None)) or rows[-1]  # 欄に出していた試合に書く
        tgt["相手デッキ"] = name
        write_results(rows)
        write_result_note(self.conf, rows)
        self.opp_done = name
        self.refresh_stats()
        w = getattr(self, "results_win", None)
        if w is not None and w.winfo_exists():
            w.refresh()
        self.sub.config(text=f"🆚 相手「{name}」を直前の試合に記録しました")

    def periodic_update_check(self):
        """つけっぱなしでも、6時間ごとに新しい版を見に行く"""
        self.start_update_check()
        self.root.after(6 * 3600 * 1000, self.periodic_update_check)

    def auto_restart_when_idle(self):
        """新しい版が届いたら、録画中でもゲーム中でもないときに、自分で再起動して切りかえる（手間なし）"""
        try:
            busy = self.rec_since is not None or find_game_pid() is not None
            # 戦績・メモ・合図の登録などの窓を開いているとき、ソフトの画面をさわっているときも待つ
            if any(isinstance(w, tk.Toplevel) and w.winfo_exists() and w.state() != "withdrawn"
                   for w in self.root.winfo_children()):
                busy = True
            if IS_WIN and self.root.state() == "normal" and user32.GetForegroundWindow() == int(self.root.wm_frame(), 16):
                busy = True
        except Exception:
            busy = True
        if busy:
            self.root.after(60000, self.auto_restart_when_idle)  # 1分ごとに見る
            return
        log("更新：ゲームをしていないので、新しい版で再起動します")
        hidden = self.root.state() == "withdrawn"
        self.on_close(restart=True, minimized=hidden)

    def start_update_check(self, manual=False):
        if manual:
            if not (UPDATE_URL or self.conf.get("update_url")):
                messagebox.showinfo(APP_NAME, "「更新の取り先」が空です。")
                return
            self.sub.config(text="🔄 新しい版がないか見ています…")

        def run():
            r = check_update(self.conf)
            self.inbox.put(("update", r, manual))
            count_ping()  # 使っている人の数を数える（1日1回だけ）
            sig = fetch_signals()  # 合図も新しくなっていないか
            if sig:
                self.inbox.put(("signals", sig))
        threading.Thread(target=run, daemon=True).start()

    def on_ht_toggle(self):
        """誘発タグを使う／使わない"""
        on = bool(self.v_ht.get())
        self.conf["handtrap_tags"] = on
        save_conf(self.conf)
        if on:
            self.l_ht.pack(fill="x", padx=8, pady=(0, 4), before=self._lb_last)
        else:
            self.l_ht.pack_forget()
        self.show_cur_parts()
        self.root.after(30, self.fit_window)

    def show_cur_parts(self):
        """試合中だけ「今の相手」の欄と「今の試合」の誘発タグを出す（試合していないときは直前の試合の欄で入れる）"""
        playing = self.rec_since is not None
        if playing:
            if not self.cb_cur_opp.winfo_manager():
                self.lbl_cur_opp.pack(side="left", before=self.btn_cur_memo)
                self.cb_cur_opp.pack(side="left", padx=4, before=self.btn_cur_memo)
        else:
            self.lbl_cur_opp.pack_forget()
            self.cb_cur_opp.pack_forget()
        if playing and not self.rec_manual and DECK_DB.ready:
            if not self.lbl_auto.winfo_manager():
                self.lbl_auto.pack(side="left", before=self.btn_cur_memo)
        else:
            self.lbl_auto.pack_forget()
        if playing and self.conf.get("handtrap_tags"):
            if not self.l_cur_ht.winfo_manager():
                self.l_cur_ht.pack(fill="x", padx=6, pady=(0, 6), after=self._rr2)
        else:
            self.l_cur_ht.pack_forget()
        self.root.after(30, self.fit_window)

    def make_ht_row(self, parent, title, cmd, tip):
        """誘発タグのボタンの行（2行に並べる）"""
        row = tk.Frame(parent)
        lbl = tk.Label(row, text=title, font=("Yu Gothic UI", 10), fg="#c05000" if "今の" in title else "black")
        lbl.pack(side="left", anchor="n", pady=(3, 0))
        htg = tk.Frame(row)
        htg.pack(side="left", padx=(6, 0))
        btns = {}
        names_ = HANDTRAPS + [HT_NONE]  # 最後に「なし」
        per = (len(names_) + 1) // 2  # 1行に入れる数（2行になるように）
        for i, name in enumerate(names_):  # ボタンはソフトに書きこんだ一覧（更新で増える）
            b = tk.Button(htg, text=name, width=5, relief="raised", bg="#f0f0f0", command=lambda n=name: cmd(n))
            b.grid(row=i // per, column=i % per, padx=(0, 3), pady=(0, 3))
            btns[name] = b
        self.add_tip(row, tip)
        return row, btns

    @staticmethod
    def paint_ht(btns, tags):
        for name, b in btns.items():
            if name in tags:
                b.config(relief="sunken", bg="#ffd27a")
            else:
                b.config(relief="raised", bg="#f0f0f0")

    def show_ht(self, r_):
        """直前の試合の誘発タグを、ボタンの押されている見た目に出す"""
        tags = set(HT_OLD.get(t, t) for t in (r_.get("誘発") or "").split("・") if t) if r_ else set()
        self.paint_ht(self.ht_btns, tags)

    def toggle_cur_ht(self, name):
        """今の試合の誘発タグをつける／はずす"""
        self.cur_ht = ht_toggle_list(self.cur_ht, name)
        self.paint_ht(self.cur_ht_btns, set(self.cur_ht))

    def toggle_ht(self, name):
        """直前の試合の誘発タグをつける／はずす"""
        rows = read_results()
        if not rows:
            return
        tgt = find_row(rows, getattr(self, "last_key", None)) or rows[-1]
        tags = [HT_OLD.get(t, t) for t in (tgt.get("誘発") or "").split("・") if t]
        tgt["誘発"] = "・".join(ht_toggle_list(tags, name))
        write_results(rows)
        write_result_note(self.conf, rows)
        self.show_ht(tgt)
        w = getattr(self, "results_win", None)
        if w is not None and w.winfo_exists():
            w.refresh()

    def open_cur_memo(self):
        """上の「📝 メモ」：試合中は今の試合のメモ、試合のあとは直前の試合のメモ"""
        if self.rec_since is not None:
            open_memo_window(self.root, self, CUR_MEMO)
        else:
            self.open_last_memo()

    def open_last_memo(self):
        rows = read_results()
        if not rows:
            messagebox.showinfo(APP_NAME, "まだ記録がありません。")
            return
        r_ = find_row(rows, getattr(self, "last_key", None)) or rows[-1]
        open_memo_window(self.root, self, row_key(r_))

    def on_last_deck(self):
        """直前の試合の自分のデッキを直す"""
        name = self.v_last_deck.get().strip()
        name = "" if name == "（なし）" else name
        rows = read_results()
        tgt = (find_row(rows, getattr(self, "last_key", None)) or rows[-1]) if rows else None  # 欄に出していた試合
        if tgt is None or (tgt.get("デッキ") or "") == name:
            return
        if name and name not in self.conf.setdefault("decks", []):  # 新しい名前は一覧にも登録
            self.conf["decks"].append(name)
            save_conf(self.conf)
            self.refresh_decks()
        tgt["デッキ"] = name
        write_results(rows)
        write_result_note(self.conf, rows)
        self.refresh_stats()
        w = getattr(self, "results_win", None)
        if w is not None and w.winfo_exists():
            w.refresh()
        self.sub.config(text=f"🃏 「{name or '（なし）'}」を直前の試合のデッキにしました")

    def register_opp(self, name):
        """相手のデッキの候補を新しくする（記録されたあとに。戦績にある名前が候補に出る）"""
        self.root.after(200, self.refresh_opps)

    def lock_boxes(self, ms=2000):
        """試合が始まる・終わる切りかわりの少しのあいだ、相手・デッキの欄をさわれないようにする"""
        boxes = [b for b in (getattr(self, "cb_cur_opp", None), getattr(self, "cb_opp", None),
                             getattr(self, "cb_last_deck", None)) if b is not None]
        for b in boxes:
            try:
                b.event_generate("<Escape>")  # 候補の一覧が開いていたら閉じる
                b.config(state="disabled")
            except Exception:
                pass
        if getattr(self, "_unlock_job", None):
            self.root.after_cancel(self._unlock_job)

        def unlock():
            self._unlock_job = None
            for b in boxes:
                try:
                    b.config(state="normal")
                except Exception:
                    pass
        self._unlock_job = self.root.after(ms, unlock)

    def my_deck_is_auto(self):
        """今のモードの自分のデッキが決まっていない（＝自動判別）か"""
        cm = getattr(self, "cur_mode_key", None)
        k_ = "deck_dc" if cm == "dc" else "deck_rank"
        return not (self.conf.get(k_, "") or "").replace(DECK_PH, "").strip()

    def on_autodeck(self, side, v, guess=None):
        """自動判別の答えが出た／変わった（guess＝まだ決めきれないときの候補）"""
        if self.rec_since is None or getattr(self, "cur_opp_linked", False):
            return  # 試合が終わったあとに出た答えは使わない
        self.auto_v = getattr(self, "auto_v", {"opp": None, "me": None})
        self.auto_g = getattr(self, "auto_g", {"opp": None, "me": None})
        self.auto_v[side] = v
        self.auto_g[side] = guess
        if side == "opp" and v:
            cur = self.opp_val(self.v_cur_opp)
            typing = self.cb_cur_opp in self._infocus or focused_widget(self.root) is self.cb_cur_opp
            if (not cur or cur == self.opp_auto) and not typing:  # 手で入れた・選んだ相手があれば、そちらが優先
                self.opp_auto = v
                self.v_cur_opp.set(v)
                self.opp_ph(self.cb_cur_opp)
        self.show_auto()

    def show_auto(self):
        """「🤖 自動判別中…」「🤖 自動：〇〇」の表示"""
        av = getattr(self, "auto_v", {"opp": None, "me": None})
        parts = []
        cur = self.opp_val(self.v_cur_opp)
        if cur and cur != self.opp_auto:
            parts.append("相手は手で入れた名前")
        elif not av.get("opp"):
            parts.append("相手は判別中…")
        else:
            parts.append(f"相手 {av['opp']}")
        if self.my_deck_is_auto():
            ag = getattr(self, "auto_g", {})
            if av.get("me"):
                parts.append(f"自分 {av['me']}")
            elif ag.get("me"):
                parts.append(f"自分は判別中…（仮：{ag['me']}）")  # まだ決めきれないが、いちばんそれらしいデッキ
            else:
                parts.append("自分は判別中…")
        self.lbl_auto.config(text="🤖 " + "／".join(parts))
        self.root.after(30, self.fit_window)

    def link_cur_opp(self, on):
        """今の試合用の相手の欄を、直前の試合用とつなぐ（試合と試合のあいだ）／はなす（試合中）"""
        self.cur_opp_linked = on
        self.v_cur_opp.set("")
        if on:
            self.lbl_cur_opp.config(text="  🆚 直前の相手", fg="black")
        else:
            self.lbl_cur_opp.config(text="  🆚 今の相手", fg="#c05000")
        self.cb_cur_opp.config(textvariable=self.v_opp if on else self.v_cur_opp)
        self.root.after(10, self.opp_ph)
        self.root.after(0, self.show_cur_parts)  # rec_since が変わったあとで出し入れする

    def on_cur_opp(self, quiet=False):
        """今の試合の相手のデッキ：試合が終わったときに記録する（試合と試合のあいだは直前の試合を直す）"""
        if getattr(self, "cur_opp_linked", False):
            self.on_opp(quiet)
            return
        name = self.opp_val(self.v_cur_opp)
        self.register_opp(name)
        if self.rec_since is not None:
            self.show_auto()
        if name and not quiet:
            self.sub.config(text=f"🆚 相手「{name}」：この試合が終わったら記録します")

    def opp_val(self, var):
        """相手の欄の中身（うすい「選択してください」は空として読む）"""
        return var.get().replace(OPP_PH, "").strip()  # 万一まざっていても取りのぞく

    def opp_var_of(self, cb):
        if cb is self.cb_opp:
            return self.v_opp
        return self.v_opp if getattr(self, "cur_opp_linked", False) else self.v_cur_opp

    def opp_ph(self, cb=None, focus=False):
        """相手の欄が空のときは、うすい字で「選択してください」と出しておく"""
        boxes = [cb] if cb is not None else [self.cb_opp, self.cb_cur_opp]
        ttk.Style(self.root).configure("PH.TCombobox", foreground="#999999")
        for b in boxes:
            var = self.opp_var_of(b)
            if focus:
                if var.get() == OPP_PH:
                    var.set("")
                b.config(style="TCombobox")
            elif var.get().strip() in ("", OPP_PH):
                if b in self._infocus or focused_widget(self.root) is b:
                    continue  # 打ちこみ中（日本語の変換中もふくむ）は出さない
                if var.get() != OPP_PH:
                    var.set(OPP_PH)
                b.config(style="PH.TCombobox")
            else:
                b.config(style="TCombobox")
        if cb is not None and not focus:  # 同じ中身をもつもう一つの欄も、見た目をそろえる
            other = self.cb_cur_opp if cb is self.cb_opp else self.cb_opp
            if self.opp_var_of(other) is self.opp_var_of(cb):
                other.config(style=cb.cget("style"))

    def deck_ph(self, key, focus=False):
        """デッキの欄が空のときは、うすい字で「デッキ名を入力してください」と出しておく"""
        v_, cb_ = self.deck_boxes[key]
        cur = v_.get().strip()
        if focus:
            if cur == DECK_PH:
                v_.set("")
            cb_.config(style="TCombobox")
        elif cur in ("", DECK_PH, "（なし）"):
            if cb_ in self._infocus or focused_widget(self.root) is cb_:
                return  # 打ちこみ中（日本語の変換中もふくむ）は出さない
            if cur != DECK_PH:
                v_.set(DECK_PH)
            ttk.Style(self.root).configure("PH.TCombobox", foreground="#999999")
            cb_.config(style="PH.TCombobox")
        else:
            cb_.config(style="TCombobox")

    def refresh_decks(self):
        for v_, cb_ in getattr(self, "deck_boxes", {}).values():
            cb_.config(values=[DECK_PH] + list(self.conf.get("decks", [])))  # いちばん上は「🤖 自動判別」
        if getattr(self, "cb_last_deck", None) is not None:
            self.cb_last_deck.config(values=["（なし）"] + list(self.conf.get("decks", [])))

    def on_deck_typing(self, key):
        """打ちこんでいるあいだも、次の試合のデッキとして使う（保存は少し待ってから）"""
        v = self.deck_boxes[key][0].get().replace(DECK_PH, "").strip()
        self.conf[key] = "" if v == "（なし）" else v
        if getattr(self, "_deck_job", None):
            self.root.after_cancel(self._deck_job)
        self._deck_job = self.root.after(800, lambda: save_conf(self.conf))

    def on_deck(self, key, register=False):
        v = self.deck_boxes[key][0].get().replace(DECK_PH, "").strip()
        self.conf[key] = "" if v == "（なし）" else v
        if register and v and v != "（なし）":  # 新しい名前はデッキの一覧にも登録
            decks = self.conf.setdefault("decks", [])
            if v not in decks:
                decks.append(v)
                self.refresh_decks()
                log(f"デッキ「{v}」を一覧に登録しました")
        save_conf(self.conf)

    def del_deck(self, key):
        v_, cb_ = self.deck_boxes[key]
        v = v_.get()
        if v in ("", "（なし）", DECK_PH):
            return
        if not messagebox.askyesno(APP_NAME, f"「{v}」をデッキの一覧から消しますか？\n（今までの戦績のデッキ名はそのまま残ります）"):
            return
        decks = self.conf.setdefault("decks", [])
        if v in decks:
            decks.remove(v)
        self.refresh_decks()
        v_.set("")
        self.on_deck(key)
        self.deck_ph(key)

    def fix_last(self):
        """直前の試合を、項目ごとに選んで直す画面"""
        rows = read_results()
        if not rows:
            messagebox.showinfo(APP_NAME, "まだ記録がありません。")
            return
        r_ = rows[-1]
        dlg = tk.Toplevel(self.root)
        dlg.title("直前の試合を直す")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        tk.Label(dlg, text=f"{no_text(r_)}　{r_.get('日付', '')[5:].replace('-', '/')} {r_.get('時刻', '')}（{r_.get('試合時間', '')}）",
                 font=("Yu Gothic UI", 11, "bold")).grid(row=0, column=0, columnspan=5, sticky="w", padx=12, pady=(12, 6))
        kind0 = kind_of(r_)
        vals = {
            "結果": tk.StringVar(value=r_.get("結果") if r_.get("結果") in ("勝ち", "負け", "引き分け") else "なし"),
            "種類": tk.StringVar(value=kind0),
            "モード": tk.StringVar(value=(r_.get("モード") if r_.get("モード") in ("ランク", "DC", "イベント", "ルームマッチ", "その他") else "その他")),
            "コイントス": tk.StringVar(value=turn_of(r_) or "不明"),
            "先後": tk.StringVar(value=order_of(r_) or "不明"),
        }
        choices = [("結果", ("勝ち", "負け", "引き分け", "なし")),
                   ("種類", ("対戦", "リプレイ", "トレーニング")),
                   ("モード", ("ランク", "DC", "イベント", "ルームマッチ", "その他")),
                   ("コイントス", ("勝ち", "負け", "不明")),
                   ("先後", ("先攻", "後攻", "不明"))]
        for i, (name, opts) in enumerate(choices, start=1):
            tk.Label(dlg, text="先攻・後攻" if name == "先後" else name).grid(row=i, column=0, sticky="w", padx=(12, 8), pady=2)
            for j, o in enumerate(opts):
                tk.Radiobutton(dlg, text=o, value=o, variable=vals[name]).grid(row=i, column=j + 1, sticky="w")
        tk.Label(dlg, text="（モードは種類が「対戦」のときだけ使います）", fg="#777").grid(row=len(choices) + 1, column=0, columnspan=5, sticky="w", padx=12)
        tk.Label(dlg, text="デッキ").grid(row=len(choices) + 2, column=0, sticky="w", padx=(12, 8), pady=(6, 2))
        v_deck = tk.StringVar(value=r_.get("デッキ") or "（なし）")
        ttk.Combobox(dlg, textvariable=v_deck, values=["（なし）"] + list(self.conf.get("decks", [])), width=28).grid(
            row=len(choices) + 2, column=1, columnspan=4, sticky="w", pady=(6, 2))
        tk.Label(dlg, text="相手のデッキ").grid(row=len(choices) + 3, column=0, sticky="w", padx=(12, 8), pady=(2, 2))
        v_opp = tk.StringVar(value=r_.get("相手デッキ") or "（なし）")
        ttk.Combobox(dlg, textvariable=v_opp, values=["（なし）"] + opp_names(self.conf), width=28).grid(
            row=len(choices) + 3, column=1, columnspan=4, sticky="w", pady=(2, 2))

        def save():
            rr = read_results()
            if not rr:
                dlg.destroy()
                return
            x = rr[-1]
            k = vals["種類"].get()
            x["種類"] = k
            res = vals["結果"].get()
            x["結果"] = "" if res == "なし" else res
            x["モード"] = vals["モード"].get() if k == "対戦" else k
            x["コイントス"] = "" if vals["コイントス"].get() == "不明" else vals["コイントス"].get()
            x["先後"] = "" if vals["先後"].get() == "不明" else vals["先後"].get()
            d_ = v_deck.get().strip()
            x["デッキ"] = "" if d_ in ("", "（なし）") else d_
            o_ = v_opp.get().strip()
            x["相手デッキ"] = "" if o_ in ("", "（なし）") else o_
            self.register_opp(x["相手デッキ"])
            write_results(rr)
            write_result_note(self.conf, rr)
            self.refresh_stats()
            dlg.destroy()

        def delete():
            if not messagebox.askyesno(APP_NAME, "直前の試合の記録を消しますか？（動画は消しません）", parent=dlg):
                return
            rr = read_results()
            if rr:
                rr.pop()
                write_results(rr)
                write_result_note(self.conf, rr)
                self.refresh_stats()
            dlg.destroy()

        bb = tk.Frame(dlg)
        bb.grid(row=len(choices) + 4, column=0, columnspan=5, sticky="we", padx=12, pady=12)
        tk.Button(bb, text="この記録を消す", command=delete).pack(side="left")
        tk.Button(bb, text="キャンセル", command=dlg.destroy).pack(side="right")
        tk.Button(bb, text="保存", width=8, command=save).pack(side="right", padx=6)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()

    def open_note(self):
        rows = read_results()
        write_result_note(self.conf, rows)
        p = self.conf.get("result_note")
        if p and os.path.exists(p) and IS_WIN:
            os.startfile(p)
        else:
            messagebox.showinfo(APP_NAME, "まだ記録がありません（試合が終わると作られます）。")

    def export_sig(self):
        if not self.conf.get("templates"):
            messagebox.showinfo(APP_NAME, "まだ合図が登録されていません。")
            return
        p = filedialog.asksaveasfilename(title="合図を書き出す", defaultextension=".zip",
                                         initialfile=f"MD録画_合図_{datetime.date.today():%Y%m%d}.zip",
                                         initialdir=desktop_dir() if IS_WIN else None, filetypes=[("zip", "*.zip")])
        if not p:
            return
        try:
            export_signals(self.conf, p)
            messagebox.showinfo(APP_NAME, f"合図 {len(self.conf['templates'])} 個を書き出しました。\n{p}\n\n"
                                          "相手は MD録画 の「合図を読みこむ」でこのファイルを選べば使えます。")
        except Exception as ex:
            messagebox.showerror(APP_NAME, f"書き出せませんでした：{ex}")

    def import_sig(self):
        p = filedialog.askopenfilename(title="合図のファイル（zip）を選ぶ", filetypes=[("zip", "*.zip"), ("すべて", "*.*")])
        if not p:
            return
        replace = False
        if self.conf.get("templates"):
            ans = messagebox.askyesnocancel(APP_NAME, "今の合図を置きかえますか？\n\nはい＝置きかえる　いいえ＝今の合図に足す")
            if ans is None:
                return
            replace = bool(ans)
        try:
            n = import_signals_zip(self.conf, p, replace)
        except Exception as ex:
            messagebox.showerror(APP_NAME, f"読みこめませんでした：{ex}")
            return
        save_conf(self.conf)
        self.v_thr.set(self.conf["threshold"])
        self.refresh_tpls()
        self.watcher.cmds.put(("reload",))
        messagebox.showinfo(APP_NAME, f"合図を {n} 個読みこみました。" + ("（同じものはとばしました）" if not replace else ""))

    def make_dist(self):
        if not self.conf.get("templates"):
            if not messagebox.askyesno(APP_NAME, "合図が登録されていません。合図なしでまとめますか？"):
                return
        p = filedialog.asksaveasfilename(title="配る用にまとめる", defaultextension=".zip", initialfile="MD録画_配布用.zip",
                                         initialdir=desktop_dir() if IS_WIN else None, filetypes=[("zip", "*.zip")])
        if not p:
            return
        try:
            self.apply_settings(quiet=True)
            make_distribution(self.conf, p)
        except Exception as ex:
            messagebox.showerror(APP_NAME, f"まとめられませんでした：{ex}")
            return
        messagebox.showinfo(APP_NAME, "配る用のzipを作りました。\n" + p + "\n\n"
                            "中身：ソフト・起動用bat・アイコン・合図（" + str(len(self.conf.get("templates", []))) + "個）・はじめに読んでね.txt\n"
                            "あなたの設定・戦績・ログ・録画は入っていません。\n\n"
                            "相手は zip を展開して「MD録画.bat」をダブルクリックするだけで、合図つきで使えます。")
        if IS_WIN:
            try:
                subprocess.run(["explorer", "/select,", os.path.normpath(p)], creationflags=NO_WINDOW)
            except Exception:
                pass

    def delete_tpl(self):
        sel = self.tree.selection()
        if not sel:
            return
        i = int(sel[0])
        e = self.conf["templates"].pop(i)
        try:
            os.remove(os.path.join(TPL_DIR, e["file"]))
        except Exception:
            pass
        save_conf(self.conf)
        self.refresh_tpls()
        self.watcher.cmds.put(("reload",))

    def capture_later(self, n=5):
        if n > 0:
            self.status.config(text=f"{n} 秒後にゲーム画面を撮ります…（ゲームを前に出して）")
            self.root.after(1000, lambda: self.capture_later(n - 1))
            return
        img = None
        try:
            pid = find_game_pid()
            hwnd = find_window_of_pid(pid) if pid else None
            cr = client_rect(hwnd) if hwnd else None
            with mss.mss() as sct:
                img = window_image(hwnd) if hwnd else None
                if img is None and cr:
                    img = grab(sct, *cr)
                if img is None:
                    m = sct.monitors[1]
                    img = grab(sct, m["left"], m["top"], m["width"], m["height"])
                    messagebox.showinfo(APP_NAME, "マスターデュエルの画面が見つからなかったので、メインの画面全体を撮りました。\n"
                                                  "ゲームの画面だけを撮った画像で登録しないと、位置がずれてうまく当たりません。")
        except Exception as e:
            messagebox.showerror(APP_NAME, f"撮れませんでした：{e}")
            return
        self.root.deiconify()
        RegisterDialog(self, img)

    def from_file(self):
        p = filedialog.askopenfilename(title="ゲーム画面の画像（スクショ）を選ぶ",
                                       filetypes=[("画像", "*.png *.jpg *.jpeg *.bmp *.webp"), ("すべて", "*.*")])
        if not p:
            return
        try:
            img = Image.open(p).convert("RGB")
        except Exception as e:
            messagebox.showerror(APP_NAME, f"開けませんでした：{e}")
            return
        RegisterDialog(self, img)

    # --- 設定
    def pick_dir(self):
        d = filedialog.askdirectory(initialdir=self.v_dir.get() or os.path.expanduser("~"))
        if d:
            self.v_dir.set(os.path.normpath(d))

    def apply_settings(self, quiet=False):
        c = self.conf
        c["save_dir"] = self.v_dir.get().strip() or DEFAULT_CONF["save_dir"]
        try:
            c["fps"] = int(self.v_fps.get())
        except ValueError:
            pass
        c["capture"] = {v: k for k, v in CAP_LABELS.items()}.get(self.v_cap.get(), "window")
        try:
            c["after_end_sec"] = max(0, int(float(self.v_after.get())))
            c["max_minutes"] = max(5, int(float(self.v_max.get())))
        except ValueError:
            pass
        try:
            v_ = self.v_max_gb.get().strip()
            c["max_gb"] = max(0.0, float(v_)) if v_ else 0
        except ValueError:
            pass
        c["threshold"] = round(float(self.v_thr.get()), 2)
        c["audio"] = bool(self.v_audio.get())
        c["one_match_only"] = bool(self.v_one.get())
        c["rec_replay"] = not bool(self.v_no_replay.get())
        c["rec_training"] = not bool(self.v_no_training.get())
        c["rec_rank"] = not bool(self.v_no_rank.get())
        c["rec_dc"] = not bool(self.v_no_dc.get())
        c["no_video"] = bool(self.v_no_video.get())
        save_conf(c)
        if not quiet:
            self.sub.config(text="設定を保存しました（次の録画から使います）")

    def on_pause(self):
        self.conf["paused"] = bool(self.v_paused.get())
        save_conf(self.conf)

    def on_autostart(self):
        want = bool(self.v_auto.get())
        ok = set_autostart(want)
        if not ok:
            self.v_auto.set(not want)
            messagebox.showerror(APP_NAME, "自動起動の設定ができませんでした（md_recorder_log.txt）")
            return
        self.conf["autostart"] = want
        save_conf(self.conf)
        self.sub.config(text="PCを起動したら自動で立ち上がります（最小化して待ちます）" if want else "自動起動をやめました")

    def on_shortcut(self):
        made = make_taskbar_shortcuts()
        if not made:
            messagebox.showerror(APP_NAME, "ショートカットを作れませんでした（md_recorder_log.txt）")
            return
        if self.conf.get("autostart"):
            set_autostart(True)  # 自動起動のほうもアイコンつきに作り直す
        messagebox.showinfo(APP_NAME,
            "デスクトップとスタートメニューに「MD録画」を作りました。\n\n"
            "タスクバーにのせるには：\n"
            "スタートボタン →「MD録画」と検索 → 出てきたものを右クリック →「タスクバーにピン留めする」\n\n"
            "（デスクトップの「MD録画」を右クリック →「その他のオプションを確認」→「タスクバーにピン留めする」でもOK）")

    def open_dir(self):
        d = self.v_dir.get()
        os.makedirs(d, exist_ok=True)
        if IS_WIN:
            os.startfile(d)

    # --- 見張りからの知らせ
    def poll(self):
        try:
            self._poll_inner()
        except Exception:
            log("画面の更新でエラー（続けます）: " + traceback.format_exc())
        finally:
            self.root.after(250, self.poll)  # エラーが出ても、画面の更新は止めない

    def _poll_one(self, m):
        k = m[0]
        if True:
            if True:
                if k == "signals":
                    n = merge_signals(self.conf, *m[1])
                    if n:
                        save_conf(self.conf)
                        self.refresh_tpls()
                        self.watcher.cmds.put(("reload",))
                        log(f"合図を新しくしました（{n}個かわりました）")
                        self.sub.config(text=f"🆕 試合の合図が新しくなりました（{n}個）")
                    return
                if k == "update":
                    if m[1]:
                        self.sub.config(text=f"🆕 新しい版（{m[1]}）が届きました。ゲームをしていないときに自動で再起動します")
                        try:
                            self.tray.notify(f"MD録画の新しい版（{m[1]}）が届きました。ゲームをしていないときに自動で切りかえます。")
                        except Exception:
                            pass
                        self.root.after(5000, self.auto_restart_when_idle)
                    elif m[2]:
                        self.sub.config(text="✔ 最新の版です" if m[1] == "" else "更新を確認できませんでした（くわしくはログ）")
                    return
                if k == "save_dir_changed":
                    self.v_dir.set(m[2])
                    save_conf(self.conf)
                    messagebox.showwarning(APP_NAME, f"保存先「{m[1]}」が見つからない（作れない）ので、\n「{m[2]}」に保存するようにしました。\n\n"
                                                     "ちがう場所にしたいときは、設定の「保存先」で変えてください。")
                elif k == "order":
                    self.v_order.set(ORDER_LABEL.get(m[1]) or "（まだ）")
                elif k == "coin":
                    lab = TURN_LABEL.get(m[1])
                    self.v_coin.set(f"🪙 {lab}" if lab else "（まだ）")
                elif k == "mode":
                    if m[1] in ("rank", "dc"):
                        self.cur_mode_key = m[1]  # 自分のデッキ（ランク用・DC用）のどちらを使うか
                    if m[1] in EXTRA_KINDS:
                        lab = EXTRA_KINDS[m[1]]
                        self.v_curmode.set(f"{MODE_ICON[lab]} {lab}")
                    else:
                        lab = MODE_LABEL.get(m[1])
                        self.v_curmode.set(f"{MODE_ICON[lab]} {lab}" if lab else "（まだ）")
                elif k == "tray":
                    self.on_tray(m[1])
                elif k == "hotkey":
                    self.watcher.cmds.put(("toggle",))
                elif k == "save_conf":
                    save_conf(self.conf)
                elif k == "state":
                    if self.rec_since is None and m[1] != self.last_state:
                        self.last_state = m[1]
                        self.set_state(m[1])
                elif k == "scores":
                    s, e = m[1], m[2]
                    thr = self.conf["threshold"]
                    if s is not None:
                        self.sub.config(text=f"開始の合図との似かた：{s:.2f}（{thr:.2f} 以上で録画開始）")
                    if e is not None and self.rec_since is not None and not self.rec_manual:
                        self.sub.config(text=f"終わりの合図との似かた：{e:.2f}（{thr:.2f} 以上で止める）")
                elif k == "recording":
                    if _memo_wins.get(CUR_MEMO) is None:
                        self.cur_memo = ""  # 新しい試合のメモは空から
                    self.lock_boxes()
                    self.link_cur_opp(False)  # 新しい試合：今の試合用の欄は空から
                    self.cur_ht = []  # 誘発タグも空から（前の試合が保存されずに終わったときの残りを消す）
                    self.paint_ht(self.cur_ht_btns, set())
                    self.rec_since = m[1]
                    self.rec_manual = m[2]
                    self.rec_novideo = len(m) > 3 and m[3]
                    self.opp_auto = None
                    self.auto_v = {"opp": None, "me": None}
                    self.auto_g = {"opp": None, "me": None}
                    self.show_auto()
                    self.btn_rec.config(text="■ 録画を止める（F8）")
                    self.sub.config(text="手動で録画中（F8 で止める）" if m[2] else
                                    ("試合中（録画しない設定なので戦績だけ記録します）" if self.rec_novideo else "試合が始まったので録画中"))
                elif k == "saved":
                    self.lock_boxes()
                    self.link_cur_opp(True)  # 試合が終わったので、直前の試合用とつなぐ
                    self.rec_since = None
                    self.last_state = "saved"
                    self.btn_rec.config(text="● 手動で録画（F8）")
                    self.status.config(text=("✔ 保存しました（" if m[1] else "✔ 記録しました（") + m[2] + "）", fg="#8ef0a0")
                    self.sub.config(text=(os.path.basename(m[1]) + " " if m[1] else "") + m[3])
                    self.rec_novideo = False
                    self.root.after(6000, lambda: setattr(self, "last_state", None))
                elif k == "result":
                    self.commit_last_edits()  # 直前の試合の欄に打ちかけがあれば、前の試合に書いておく
                    self.lock_boxes()
                    name = self.opp_val(self.v_cur_opp)
                    rows_ = read_results()
                    if rows_:
                        ch_ = False
                        if name:  # 試合中に入れた相手のデッキを記録
                            rows_[-1]["相手デッキ"] = name
                            self.opp_done = name
                            ch_ = True
                        if self.cur_ht:  # 試合中につけた誘発タグを記録
                            order_ = list(HANDTRAPS)
                            rows_[-1]["誘発"] = "・".join(sorted(self.cur_ht, key=lambda t: order_.index(t) if t in order_ else 99))
                            ch_ = True
                            self.cur_ht = []  # 次の試合のために空にもどす
                            self.paint_ht(self.cur_ht_btns, set())
                        memo_ = attach_cur_memo(self, rows_[-1])  # 試合中に書いたメモを記録
                        if memo_:
                            rows_[-1]["メモ"] = memo_
                            ch_ = True
                        if ch_:
                            write_results(rows_)
                            write_result_note(self.conf, rows_)
                    w_ = getattr(self, "results_win", None)
                    if w_ is not None and w_.winfo_exists():
                        w_.refresh()
                    self.refresh_stats()
                    lab = RESULT_LABEL.get(m[1], "?")
                    self.root.after(100, lambda lab=lab: self.status.config(
                        text=self.status.cget("text") + f"　{lab}", fg="#8ef0a0"))
                elif k == "autodeck":
                    self.on_autodeck(m[1], m[2], m[4] if len(m) > 4 else None)
                elif k == "paused":
                    self.v_paused.set(True)
                    self.root.after(6100, lambda: self.sub.config(text="1試合録ったので停止しました（「見張りを休む」を外すと再開）"))
                elif k == "status":
                    self.status.config(text=m[1], fg="#ff8080" if m[2] == "err" else "white")
                    if m[2] in ("err", "discard"):  # 録画が終わった（保存しなかった）
                        self.rec_since = None
                        self.btn_rec.config(text="● 手動で録画（F8）")
                        self.link_cur_opp(True)

    def _poll_inner(self):
        while True:
            try:
                m = self.inbox.get_nowait()
            except queue.Empty:
                break
            try:
                self._poll_one(m)
            except Exception:  # 1つの知らせでエラーが出ても、ほかの知らせと画面の更新は続ける
                log(f"知らせ「{m[0]}」の処理でエラー: " + traceback.format_exc())
        if getattr(self, "tray", None) is not None:
            t = self.status.cget("text")
            if t != getattr(self, "_tray_text", None):
                self._tray_text = t
                self.tray.set_title(t)
        if self.rec_since is not None:
            sec = int(time.time() - self.rec_since)
            if getattr(self, "rec_novideo", False):
                self.status.config(text=f"● 記録中（録画なし）　{sec // 60:02d}:{sec % 60:02d}", fg="#ffb35a")
            else:
                self.status.config(text=f"● 録画中　{sec // 60:02d}:{sec % 60:02d}", fg="#ff5a5a")
            self.root.title(f"● 録画中 {sec // 60:02d}:{sec % 60:02d} - MD録画")
        else:
            self.root.title("マスターデュエル 自動録画")

    def on_tray(self, what):
        if what == "ready":
            self.tray_ready = True
            if self.start_hidden and self.root.state() != "normal":
                self.root.withdraw()
        elif what == "open":
            self.show_window()
        elif what == "results":
            self.show_window()
            self.show_results()
        elif what == "toggle":
            self.watcher.cmds.put(("toggle",))
        elif what == "pause":
            self.v_paused.set(not self.v_paused.get())
            self.on_pause()
        elif what == "quit":
            self.show_window()
            self.on_close()
        elif what == "restart":
            self.show_window()
            self.on_close(restart=True)

    def show_window(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()

    def set_state(self, st):
        txt = {
            "wait": ("マスターデュエルの起動を待っています", "white"),
            "nowin": ("ゲームが最小化されています（最小化中は録れません）", "#ffd27a"),
            "notpl": ("まず「試合の合図」を登録してください", "#ffd27a"),
            "watch": ("見張り中：試合が始まったら録画します", "#9fd0ff"),
            "paused": ("お休み中（自動では録画しません）", "#c0c0c0"),
        }.get(st)
        if txt:
            self.status.config(text=txt[0], fg=txt[1])
            if st in ("wait", "paused", "notpl"):
                self.sub.config(text="F8 でいつでも手動録画できます")

    def update_sig_btn(self):
        n = len(self.conf.get("templates", []))
        if self.conf.get("sig_collapsed", True):
            self.sig_btn.config(text=f"▶ 試合の合図（{n}個）　ひらく")
        else:
            self.sig_btn.config(text=f"▼ 試合の合図（{n}個）　たたむ")

    def toggle_sig(self):
        """試合の合図の欄をたたむ／ひらく"""
        col = not self.conf.get("sig_collapsed", True)
        self.conf["sig_collapsed"] = col
        save_conf(self.conf)
        if col:
            self.sig_frame.pack_forget()
        else:
            self.sig_frame.pack(fill="both", expand=True, padx=10, pady=4, after=self.sig_btn)
        self.update_sig_btn()
        self.fit_window()

    def toggle_compact(self, on=None):
        """小さくするモード：見張りの状態・今のモード／コイン／先後／相手・直前の試合だけ出す"""
        on = (not self.conf.get("compact", False)) if on is None else on
        r, rf = self.root, self._rf
        self.l_cur_ht.pack_forget()  # 試合中だけ出す欄は、あとで出しなおす
        if on and not getattr(self, "_compact_saved", None):
            self._compact_saved = {p: [(w, w.pack_info()) for w in p.pack_slaves()] for p in (r, rf)}
            keep = {r: (self._top, rf, self._lf_last), rf: (self._rr2,)}
            for p, lst in self._compact_saved.items():
                for w, info in lst:
                    if w not in keep[p]:
                        w.pack_forget()
            rf.config(text=" 今の試合 ")
            self.btn_compact.config(text="▢ 元にもどす")
            self.btn_top_results.pack(side="left", padx=(6, 0))
            # 黒い帯も小さく：1行だけ、文字も小さく
            self.status.config(font=("Yu Gothic UI", 11, "bold"))
            self.status.pack_configure(pady=(5, 5))
            self.sub.pack_forget()
            self._tb.place_configure(y=4)
        elif not on and getattr(self, "_compact_saved", None):
            for p, lst in self._compact_saved.items():
                for w, info in lst:
                    w.pack_forget()
                for w, info in lst:  # 元の順番で置きなおす
                    info = {k: v for k, v in info.items() if k != "in"}
                    w.pack(**info)
            self._compact_saved = None
            rf.config(text=" 戦績 ")
            self.btn_compact.config(text="▣ 小さく")
            self.btn_top_results.pack_forget()
            self.status.config(font=("Yu Gothic UI", 15, "bold"))
            self.status.pack_configure(pady=(10, 0))
            self.sub.pack(fill="x", padx=12, pady=(0, 10), after=self.status)
            self._tb.place_configure(y=10)
        self.show_cur_parts()
        self.conf["compact"] = bool(on)
        save_conf(self.conf)
        self.root.after(30, self.fit_window)

    def add_tip(self, widget, text):
        """マウスを乗せたときだけ小さく説明を出す"""
        tip = {}

        def show(e):
            if tip.get("w"):
                return
            t = tk.Toplevel(widget)
            t.wm_overrideredirect(True)
            t.attributes("-topmost", True)
            tk.Label(t, text=text, bg="#ffffe0", relief="solid", borderwidth=1, font=("Yu Gothic UI", 9)).pack()
            t.geometry(f"+{widget.winfo_rootx() + 10}+{widget.winfo_rooty() + widget.winfo_height() + 4}")
            tip["w"] = t

        def hide(e):
            if tip.get("w"):
                tip["w"].destroy()
                tip["w"] = None

        widget.bind("<Enter>", show, add="+")
        widget.bind("<Leave>", hide, add="+")
        widget.bind("<ButtonPress>", hide, add="+")

    def fit_window(self):
        """中身が全部見える大きさにする（画面より大きいときは画面に合わせる）"""
        r = self.root
        r.update_idletasks()
        w = max(600, r.winfo_reqwidth() + 10)
        h = r.winfo_reqheight() + 10
        sh = r.winfo_screenheight() - 80
        sw = r.winfo_screenwidth() - 40
        w, h = min(w, sw), min(h, sh)
        r.geometry(f"{w}x{h}")
        r.minsize(min(w, 560), min(h, 300))

    def on_x(self):
        """×ボタン：終わらずに隠して、裏で見張りを続ける"""
        self.apply_settings(quiet=True)
        if self.tray.ready:
            self.root.withdraw()  # タスクバーからも消える
            if not self.tray.told:
                self.tray.told = True
                self.tray.notify("裏で見張りを続けています。時計の横のアイコンから開けます。")
        else:
            self.root.iconify()

    def on_close(self, restart=False, minimized=False):
        if self.rec_since is not None:
            if not messagebox.askyesno(APP_NAME, "録画中です。止めて保存してから" + ("再起動" if restart else "終了") + "しますか？"):
                return
        for mw in list(_memo_wins.values()):  # 開いているメモの窓は、書きかけを保存してから閉じる
            try:
                if mw.winfo_exists() and mw.txt.edit_modified() and mw.memo_key != CUR_MEMO:
                    mw.save(close=False)
            except Exception:
                log("メモを保存できません: " + traceback.format_exc())
        self.status.config(text="再起動しています…" if restart else "終了しています…")
        self.root.update()
        self.apply_settings(quiet=True)
        self.watcher.cmds.put(("quit",))
        self.watcher.join(timeout=30)
        self.hotkey.stop()
        self.tray.stop()
        self.root.destroy()
        if restart:  # 新しいソフトを開く（前のが終わるのを待ってから起動する）
            try:
                subprocess.Popen([sys.executable, os.path.abspath(__file__), "--restart"] + (["--minimized"] if minimized else []),
                                 cwd=APP_DIR)
            except Exception:
                log("再起動できません: " + traceback.format_exc())


# ------------------------------------------------------------ アイコン
def make_icon():
    """紺の四角に、カードと赤い録画の丸のアイコンを作る"""
    if os.path.exists(ICON_PATH):
        return ICON_PATH
    try:
        from PIL import ImageDraw
        S = 256
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((8, 8, S - 8, S - 8), radius=52, fill=(31, 36, 48, 255))
        # カード
        d.rounded_rectangle((44, 40, 150, 196), radius=14, fill=(214, 170, 72, 255))
        d.rounded_rectangle((58, 56, 136, 130), radius=6, fill=(70, 96, 150, 255))
        d.rectangle((58, 142, 136, 150), fill=(120, 90, 40, 255))
        d.rectangle((58, 160, 120, 166), fill=(120, 90, 40, 255))
        # 録画の丸
        d.ellipse((128, 128, 232, 232), fill=(255, 255, 255, 255))
        d.ellipse((140, 140, 220, 220), fill=(232, 45, 60, 255))
        im.save(ICON_PATH, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return ICON_PATH
    except Exception:
        log("アイコンを作れませんでした: " + traceback.format_exc())
        return None


def make_lnk(lnk_path, minimized=False):
    """pythonw で md_recorder.pyw を開くショートカットを作る"""
    env = dict(os.environ)
    env["MDR_LNK"] = lnk_path
    env["MDR_TGT"] = pythonw_path()
    env["MDR_ARGS"] = f'"{os.path.abspath(__file__)}"' + (" --minimized" if minimized else "")
    env["MDR_WD"] = APP_DIR
    env["MDR_ICO"] = make_icon() or ""
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:MDR_LNK);"
          "$s.TargetPath=$env:MDR_TGT;$s.Arguments=$env:MDR_ARGS;$s.WorkingDirectory=$env:MDR_WD;"
          "if($env:MDR_ICO){$s.IconLocation=$env:MDR_ICO+',0'};"
          "$s.Description='マスターデュエル 自動録画';"
          + ("$s.WindowStyle=7;" if minimized else "") + "$s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       env=env, capture_output=True, creationflags=NO_WINDOW, timeout=30)
    if r.returncode != 0 or not os.path.exists(lnk_path):
        log("ショートカットを作れませんでした: " + lnk_path + " " + r.stderr.decode("cp932", "replace"))
        return False
    return True


def desktop_dir():
    try:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY
        if buf.value:
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def make_taskbar_shortcuts():
    made = []
    for folder in (desktop_dir(),
                   os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")):
        try:
            os.makedirs(folder, exist_ok=True)
            p = os.path.join(folder, "MD録画.lnk")
            if make_lnk(p):
                made.append(p)
        except Exception:
            log("ショートカット: " + traceback.format_exc())
    return made


# ------------------------------------------------------------ 自動起動（スタートアップにショートカット）
def startup_lnk():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "MD録画.lnk")


def pythonw_path():
    exe = sys.executable
    d, b = os.path.split(exe)
    if b.lower() == "python.exe" and os.path.exists(os.path.join(d, "pythonw.exe")):
        return os.path.join(d, "pythonw.exe")
    return exe


def set_autostart(on):
    lnk = startup_lnk()
    try:
        if not on:
            if os.path.exists(lnk):
                os.remove(lnk)
            return True
        return make_lnk(lnk, minimized=True)
    except Exception:
        log("自動起動の設定に失敗: " + traceback.format_exc())
        return False


# ------------------------------------------------------------ 起動
def fix_shortcuts():
    """ソフトの場所が変わったので、今あるショートカット（デスクトップ・スタート・タスクバー・自動起動）を作りなおす"""
    ap = os.environ.get("APPDATA", "")
    for p in (os.path.join(desktop_dir(), "MD録画.lnk"),
              os.path.join(ap, "Microsoft", "Windows", "Start Menu", "Programs", "MD録画.lnk"),
              os.path.join(ap, "Microsoft", "Internet Explorer", "Quick Launch", "User Pinned", "TaskBar", "MD録画.lnk")):
        try:
            if os.path.exists(p):
                make_lnk(p)
        except Exception:
            log("ショートカットを直せません: " + traceback.format_exc())
    try:
        if os.path.exists(startup_lnk()):
            make_lnk(startup_lnk(), minimized=True)
    except Exception:
        log("自動起動を直せません: " + traceback.format_exc())


def main():
    if IS_WIN:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        globals()["_mutex"] = k32.CreateMutexW(None, False, "MasterDuelAutoRecorder_Mutex")
        if "--restart" in sys.argv:  # 再起動：前のソフトが終わるまで少し待つ
            for _ in range(40):
                if ctypes.get_last_error() != 183:
                    break
                k32.CloseHandle(globals()["_mutex"])
                time.sleep(0.5)
                globals()["_mutex"] = k32.CreateMutexW(None, False, "MasterDuelAutoRecorder_Mutex")
        if ctypes.get_last_error() == 183:  # もう起動している
            r = tk.Tk()
            r.withdraw()
            messagebox.showinfo(APP_NAME, "MD録画はもう起動しています（タスクバーを見てください）。")
            return
    MOVED = move_into_sub()  # 二重起動でないと分かってから移す（前の版が動いている間は動かさない）
    if MOVED:
        log("「中身」フォルダへ移しました: " + "、".join(MOVED))
        if IS_WIN and "md_recorder.pyw" in MOVED:
            fix_shortcuts()
    App(minimized="--minimized" in sys.argv).root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        _fatal("MD録画がエラーで開けませんでした。\n同じフォルダの md_recorder_log.txt を、くれた人に送ってください。\n\n"
               + traceback.format_exc()[-1500:])
