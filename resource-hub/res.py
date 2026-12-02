# -*- coding: utf-8 -*-
"""
res.py — 本地资源数据库 (Resource Hub)
单一入口：扫描建库 / 检索 / 标签 / 重复项 / 报表 / 测试归档

用法：
  python res.py init
  python res.py scan [-v]
  python res.py stat
  python res.py ls [--kind K] [--domain D] [--ext E] [--min-size MB] [--since YYYY-MM] [--tag T] [-n N]
  python res.py find <关键词> [-n N]
  python res.py show <id>
  python res.py dup [-n N]
  python res.py bundles [--min-entries N]
  python res.py tag ls | add | rm
  python res.py note <id> <文本>
  python res.py stash <id...> --to <目录>        # 测试性复制归档（不改动原文件）
  python res.py report
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import unicodedata
import zipfile
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")

# ---------------------------------------------------------------- 基础工具

def load_cfg() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def db_path(cfg: dict) -> str:
    p = cfg.get("db", "db/resource.db")
    return p if os.path.isabs(p) else os.path.join(HERE, p)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def fmt_size(n) -> str:
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f}{u}" if u == "B" else f"{n:.1f}{u}"
        n /= 1024
    return f"{n:.1f}TB"


def dwidth(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(s))


def pad(s, w, align="<") -> str:
    s = str(s)
    d = w - dwidth(s)
    if d <= 0:
        return s
    return (s + " " * d) if align == "<" else (" " * d + s)


def table(headers, rows, aligns=None):
    aligns = aligns or ["<"] * len(headers)
    widths = [dwidth(h) for h in headers]
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], dwidth(c))
    print("  ".join(pad(h, widths[i], aligns[i]) for i, h in enumerate(headers)))
    print("  ".join("-" * w for w in widths))
    for r in rows:
        print("  ".join(pad(c, widths[i], aligns[i]) for i, c in enumerate(r)))


# ---------------------------------------------------------------- 分类规则

EXT_KIND = {
    ".jpg": "image", ".jpeg": "image", ".png": "image", ".webp": "image",
    ".gif": "image", ".bmp": "image", ".ico": "image", ".heic": "image",
    ".mp4": "video", ".mkv": "video", ".mov": "video", ".avi": "video", ".flv": "video",
    ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".flac": "audio", ".aac": "audio",
    ".pdf": "doc", ".doc": "doc", ".docx": "doc", ".xls": "doc", ".xlsx": "doc",
    ".ppt": "doc", ".pptx": "doc", ".md": "doc", ".txt": "doc", ".rtf": "doc",
    ".csv": "doc", ".readme": "doc",
    ".zip": "archive", ".7z": "archive", ".rar": "archive", ".gz": "archive",
    ".tar": "archive", ".apk": "archive", ".jar": "archive", ".nupkg": "archive",
    ".cpp": "code", ".c": "code", ".h": "code", ".hpp": "code", ".py": "code",
    ".cs": "code", ".js": "code", ".ts": "code", ".java": "code", ".ui": "code",
    ".vbp": "code", ".frm": "code", ".bas": "code", ".dsp": "code", ".dsw": "code",
    ".vcxproj": "code", ".sln": "code", ".pro": "code", ".qrc": "code", ".rc": "code",
    ".db": "data", ".sqlite": "data", ".sdf": "data", ".db-wal": "data", ".db-shm": "data",
    ".mmkv": "data", ".sqlite-wal": "data",
    ".xml": "config", ".json": "config", ".yaml": "config", ".yml": "config",
    ".ini": "config", ".toml": "config", ".dat": "wxdata",
    ".dll": "binary", ".exe": "binary", ".ocx": "binary", ".so": "binary",
    ".obj": "build", ".pch": "build", ".ipch": "build", ".pdb": "build",
    ".ilk": "build", ".tlog": "build", ".lib": "build", ".a": "build",
    ".o": "build", ".dcu": "build", ".idb": "build", ".plg": "build",
    ".ncb": "build", ".opt": "build", ".aps": "build", ".clw": "build",
    ".class": "build", ".dcr": "build", ".res": "build", ".resources": "build",
    ".exp": "build", ".cache": "build", ".log": "build", ".ilk2": "build",
    ".manifest": "build", ".lastbuildstate": "build", ".scc": "build",
    ".frx": "build", ".vbw": "build", ".suo": "build", ".user": "build",
    ".thumb": "thumb", ".material": "config",
}

# (领域, 关键词) —— 从上到下优先匹配 路径 + 文件名
DOMAIN_RULES = [
    ("hardware", ["rfid", "ic卡", "读写器", "读卡器", "写卡", "串口", "rs232", "rs485",
                  "xk600", "xk610", "mcu", "单片机", "stm32", "k230", "激光", "laser",
                  "14443", "15693", "ultralight", "s50", "s70", "em4135", "天线",
                  "扫描枪", "hid转换", "kvm", "modbus", "can总线", "pcb", "原理图",
                  "通讯协议", "通信协议", "module", "ch9350", "3310"]),
    ("academic", ["论文", "作业", "课程", "考试", "实验报告", "开题", "答辩", "综述",
                  "毕设", "文献", "paper", "simfir", "mowa", "专业2027", "同学录",
                  "大模型", "unity_新版本"]),
    ("product", ["prd", "需求", "npc", "策划", "workbuddy", "原型", "交互", "产品文档",
                 "npcconfig", "协议v1", "json v1"]),
    ("design", ["素材", "psd", "图标", "界面", "ui_", "建模", "模型", "场景", "贴图",
                "unity", "unreal", "ue5", "动画", "渲染", "字体", "png", "webp",
                "c4d", "blender", "spine", "live2d"]),
    ("software", ["sdk", "demo", "源码", "代码", "程序", "工具", "apk", "安装包",
                  "驱动", "插件", "开发包", "library", "npk", "函数库"]),
    ("media", ["视频", "剪辑", "录音", "bgm", "音乐", "mv", "花絮"]),
    ("archive", ["压缩", "打包", "合集", "备份"]),
]

DOMAIN_BY_SOURCE = {
    "emoticon": "expression",
    "cache": "cache",
    "chat_media": "chat",
    "chat_video": "chat",
    "appdata": "appdata",
    "business": "appdata",
    "unknown": "unsorted",
}

MAGIC = [
    (b"\x89PNG", "image"), (b"\xff\xd8\xff", "image"), (b"GIF8", "image"),
    (b"RIFF", "media"), (b"%PDF", "doc"), (b"PK\x03\x04", "archive"),
    (b"Rar!", "archive"), (b"7z\xbc\xaf", "archive"), (b"\x7fELF", "binary"),
    (b"MZ", "binary"), (b"SQLite format 3", "data"), (b"ID3", "audio"),
    (b"OggS", "audio"), (b"\x1f\x8b", "archive"), (b"{\\rtf", "doc"),
    (b"BM", "image"), (b"II*\x00", "image"), (b"MM\x00*", "image"),
    (b"\xd0\xcf\x11\xe0", "doc"),
]


def sniff(path: str) -> str | None:
    try:
        with open(path, "rb") as f:
            head = f.read(32)
    except OSError:
        return None
    for sig, kind in MAGIC:
        if head.startswith(sig):
            return "media" if kind == "media" else kind
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "video"
    printable = sum(1 for b in head if 9 <= b <= 13 or 32 <= b < 127)
    if printable / max(len(head), 1) > 0.9:
        return "text"
    return None


def classify(rel: str, name: str, size: int, abspath: str):
    """返回 (kind, domain, source)"""
    segs = [s.lower() for s in rel.split("\\")]
    low = "\\" + "\\".join(segs)
    ext = os.path.splitext(name)[1].lower()

    # 去掉账号目录层，得到相对微信数据结构的位置
    parts = segs[1:] if len(segs) > 1 and segs[0].startswith("wxid_") else segs
    sub = "\\".join(parts)

    # 来源
    if sub.startswith("business\\emoticon"):
        source = "emoticon"
    elif sub.startswith("cache\\") or sub.startswith("temp\\"):
        source = "cache"
    elif sub.startswith("msg\\file"):
        source = "msg_file"
    elif sub.startswith("msg\\attach"):
        source = "chat_media"
    elif sub.startswith("msg\\video"):
        source = "chat_video"
    elif sub.startswith("db_storage") or sub.startswith("config") or sub.startswith("all_users") \
            or sub.startswith("apm_record") or sub.startswith("resource"):
        source = "appdata"
    elif sub.startswith("business"):
        source = "business"
    else:
        source = "unknown"

    # 类型
    if ext == ".thumb" or name.endswith("_t") or name.endswith("_thumb") or "_thumb." in name \
            or "\\thumb\\" in low or "\\thumbstore\\" in low:
        kind = "thumb"
    elif ext in EXT_KIND and EXT_KIND[ext] != "wxdata":
        kind = EXT_KIND[ext]
    else:
        kind = "other"
        if "\\img\\" in low or "\\image\\" in low or "\\head_image" in low:
            kind = "image"
        elif "\\video\\" in low or "\\voice\\" in low or "\\rec\\" in low:
            kind = "video"
        elif "\\mmkv\\" in low or sub.startswith("db_storage") or "\\dat\\" in low:
            kind = "data"
        elif ext == ".dat":
            kind = "wxdata"
        else:
            sig = sniff(abspath) if os.path.isfile(abspath) else None
            if sig:
                kind = sig


    # 领域
    domain = None
    for d, kws in DOMAIN_RULES:
        for kw in kws:
            if kw in low:
                domain = d
                break
        if domain:
            break
    if not domain:
        domain = DOMAIN_BY_SOURCE.get(source, "unsorted")
        if source in ("msg_file", "unknown"):
            domain = {
                "image": "media", "video": "media", "audio": "media",
                "doc": "doc", "archive": "archive", "code": "software",
                "data": "doc", "config": "doc", "binary": "software",
                "build": "build", "thumb": "cache", "wxdata": "chat",
                "text": "doc",
            }.get(kind, "unsorted")
    return kind, domain, source


PKG_DEPTH = 4  # wxid\msg\file\2026-11\<包或文件> = 4 段，即「一个条目」的边界


def package_of(rel: str, source: str = "") -> str:
    """把文件归到「一次收发/一个包」的粒度（用于 items 聚合）。"""
    segs = rel.split("\\")
    if len(segs) > 1 and segs[0].lower().startswith("wxid_"):
        segs = segs[1:]
    if source in ("chat_media", "chat_video", "cache", "emoticon", "appdata", "business", "unknown"):
        return rel  # 这些来源里，每个文件本身就是一次收发的内容
    return "\\".join(segs[:PKG_DEPTH])


def scope_key(rel: str, source: str = "") -> str:
    """判重用的「归属」：同一目录里的文件（如 img + img_h 缩略图）算同一份。"""
    segs = rel.split("\\")
    if len(segs) > 1 and segs[0].lower().startswith("wxid_"):
        segs = segs[1:]
    if source == "msg_file" and len(segs) >= 4:
        return "\\".join(segs[:4])
    return "\\".join(segs[:-1]) if len(segs) > 1 else rel


def zip_name(info) -> str:
    """微信收到的压缩包常是 GBK 名 + cp437 标志，还原成中文。"""
    n = info.filename
    if not info.flag_bits & 0x800:
        for enc in ("gbk", "utf-8"):
            try:
                return n.encode("cp437").decode(enc)
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
    return n


def partial_hash(path: str, size: int) -> str:
    h = hashlib.sha1()
    try:
        with open(path, "rb") as f:
            if size <= 131072:
                h.update(f.read())
            else:
                h.update(f.read(65536))
                f.seek(-65536, os.SEEK_END)
                h.update(f.read(65536))
    except OSError:
        return ""
    return h.hexdigest()


# ---------------------------------------------------------------- 数据库

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS roots(
  id INTEGER PRIMARY KEY, label TEXT UNIQUE, path TEXT, added TEXT
);

CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY,
  root_id INTEGER NOT NULL REFERENCES roots(id),
  rel TEXT NOT NULL,
  abspath TEXT NOT NULL,
  name TEXT NOT NULL,
  ext TEXT,
  size INTEGER,
  mtime TEXT,
  mtime_ns INTEGER,
  kind TEXT, domain TEXT, source TEXT,
  phash TEXT, fhash TEXT,
  dup_group TEXT, dup_keep INTEGER DEFAULT 0, dup_scope TEXT,
  present INTEGER DEFAULT 1,
  first_seen TEXT, last_seen TEXT,
  note TEXT,
  origin TEXT NOT NULL DEFAULT 'scan',
  confidence REAL NOT NULL DEFAULT 0,
  verified INTEGER NOT NULL DEFAULT 0,
  UNIQUE(root_id, rel)
);
CREATE INDEX IF NOT EXISTS ix_files_kind ON files(kind);
CREATE INDEX IF NOT EXISTS ix_files_domain ON files(domain);
CREATE INDEX IF NOT EXISTS ix_files_source ON files(source);
CREATE INDEX IF NOT EXISTS ix_files_size ON files(size DESC);
CREATE INDEX IF NOT EXISTS ix_files_phash ON files(phash);
CREATE INDEX IF NOT EXISTS ix_files_present ON files(present);

CREATE TABLE IF NOT EXISTS tags(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE, created TEXT
);
CREATE TABLE IF NOT EXISTS file_tags(
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  PRIMARY KEY(file_id, tag_id)
);

CREATE TABLE IF NOT EXISTS archive_entries(
  id INTEGER PRIMARY KEY,
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  name TEXT, usize INTEGER, csize INTEGER, method TEXT
);
CREATE INDEX IF NOT EXISTS ix_ae_file ON archive_entries(file_id);

CREATE TABLE IF NOT EXISTS scans(
  id INTEGER PRIMARY KEY, started TEXT, finished TEXT, root TEXT,
  nfiles INTEGER, nbytes INTEGER, added INTEGER, changed INTEGER,
  missing INTEGER, seconds REAL, note TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
  name, rel, extra, tokenize='trigram'
);
"""


def connect(cfg: dict) -> sqlite3.Connection:
    p = db_path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    con = sqlite3.connect(p)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    migrate(con)
    return con


MIGRATIONS = {
    "files": [
        ("dup_scope", "TEXT"), ("note", "TEXT"),
        ("origin", "TEXT NOT NULL DEFAULT 'scan'"),
        ("confidence", "REAL NOT NULL DEFAULT 0"),
        ("verified", "INTEGER NOT NULL DEFAULT 0"),
    ],
}


def migrate(con):
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for name, decl in cols:
            if name not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    con.commit()


def cmd_init(cfg, args):
    con = connect(cfg)
    for r in cfg.get("roots", []):
        con.execute("INSERT INTO roots(label,path,added) VALUES(?,?,?) "
                    "ON CONFLICT(label) DO UPDATE SET path=excluded.path",
                    (r["label"], r["path"], now_iso()))
    con.commit()
    print("数据库已初始化:", db_path(cfg))
    for row in con.execute("SELECT label, path FROM roots"):
        print(f"  root {row['label']}: {row['path']}")


def cmd_root(cfg, args):
    con = connect(cfg)
    if args.action == "ls":
        for r in con.execute("""SELECT r.*, (SELECT COUNT(*) FROM files f
                                WHERE f.root_id=r.id AND f.present=1) n,
                                (SELECT COALESCE(SUM(size),0) FROM files f
                                WHERE f.root_id=r.id AND f.present=1) s
                                FROM roots r"""):
            print(f"  {r['label']:12s} {fmt_size(r['s']):>9}  {r['n']:6d} 个  {r['path']}")
        return
    if args.action == "add":
        p = os.path.abspath(args.path)
        if not os.path.isdir(p):
            print("目录不存在:", p); return
        con.execute("INSERT INTO roots(label,path,added) VALUES(?,?,?) "
                    "ON CONFLICT(label) DO UPDATE SET path=excluded.path",
                    (args.label, p, now_iso()))
        con.commit()
        print(f"已加入根目录 {args.label}: {p}\n下一步: python res.py scan")
    elif args.action == "rm":
        rid = con.execute("SELECT id FROM roots WHERE label=?", (args.label,)).fetchone()
        if not rid:
            print("无此根目录:", args.label); return
        con.execute("DELETE FROM files WHERE root_id=?", (rid["id"],))
        con.execute("DELETE FROM roots WHERE id=?", (rid["id"],))
        con.commit()
        print("已移除（含其索引记录，原文件未动）")


# ---------------------------------------------------------------- 扫描

INDEX_EXTS = {".zip", ".jar", ".apk", ".nupkg"}
MAX_ENTRIES = 20000


def cmd_scan(cfg, args):
    con = connect(cfg)
    verbose = args.verbose
    roots = [dict(r) for r in con.execute("SELECT * FROM roots")]
    if not roots:
        print("没有配置根目录，先运行 res.py init")
        return

    total_added = total_changed = total_missing = 0
    t0 = time.time()
    full = getattr(args, "full", False)

    for root in roots:
        started = now_iso()
        base = root["path"]
        if not os.path.isdir(base):
            print(f"[!] 根目录不存在: {base}")
            continue

        existing = {}
        for r in con.execute("SELECT id,rel,size,mtime_ns,phash,fhash FROM files WHERE root_id=?",
                             (root["id"],)):
            existing[r["rel"]] = dict(r)

        seen = set()
        added = changed = 0
        nbytes = 0
        nfiles = 0

        for b, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in (".git",)]
            for ff in files:
                p = os.path.join(b, ff)
                rel = os.path.relpath(p, base).replace("/", "\\")
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                seen.add(rel)
                nfiles += 1
                nbytes += st.st_size
                old = existing.get(rel)
                if (not full) and old and old["size"] == st.st_size and old["mtime_ns"] == st.st_mtime_ns:
                    con.execute("UPDATE files SET present=1, last_seen=? WHERE id=?",
                                (now_iso(), old["id"]))
                    if verbose:
                        print(f"  = {fmt_size(st.st_size):>9}  {rel}")
                    continue

                kind, domain, source = classify(rel, ff, st.st_size, p)
                ph = partial_hash(p, st.st_size)
                mtime = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
                if old:
                    con.execute("""UPDATE files SET abspath=?,name=?,ext=?,size=?,mtime=?,mtime_ns=?,
                                   kind=?,domain=?,source=?,phash=?,fhash=NULL,
                                   present=1,last_seen=?,dup_group=NULL,dup_scope=NULL WHERE id=?""",
                                (p, ff, os.path.splitext(ff)[1].lower(), st.st_size, mtime,
                                 st.st_mtime_ns, kind, domain, source, ph, now_iso(), old["id"]))
                    changed += 1
                    fid = old["id"]
                else:
                    cur = con.execute("""INSERT INTO files(root_id,rel,abspath,name,ext,size,mtime,
                                  mtime_ns,kind,domain,source,phash,present,first_seen,last_seen)
                                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
                                (root["id"], rel, p, ff, os.path.splitext(ff)[1].lower(),
                                 st.st_size, mtime, st.st_mtime_ns, kind, domain, source,
                                 ph, now_iso(), now_iso()))
                    fid = cur.lastrowid
                    added += 1
                if verbose:
                    print(f"  + {fmt_size(st.st_size):>9}  {rel}")

                ext = os.path.splitext(ff)[1].lower()
                if ext in INDEX_EXTS:
                    con.execute("DELETE FROM archive_entries WHERE file_id=?", (fid,))
                    try:
                        with zipfile.ZipFile(p) as zf:
                            infos = zf.infolist()[:MAX_ENTRIES]
                            con.executemany(
                                "INSERT INTO archive_entries(file_id,name,usize,csize,method) VALUES(?,?,?,?,?)",
                                [(fid, zip_name(i), i.file_size, i.compress_size,
                                  "stored" if i.compress_type == 0 else "deflate") for i in infos])
                    except (zipfile.BadZipFile, OSError, RuntimeError):
                        pass

        missing = 0
        for rel_name, row in existing.items():
            if rel_name not in seen:
                con.execute("UPDATE files SET present=0 WHERE id=?", (row["id"],))
                missing += 1

        con.execute("""INSERT INTO scans(started,finished,root,nfiles,nbytes,added,changed,missing,seconds,note)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (started, now_iso(), root["label"], nfiles, nbytes, added, changed,
                     missing, round(time.time() - t0, 2), None))
        con.commit()
        total_added += added
        total_changed += changed
        total_missing += missing
        print(f"[scan] {root['label']}: {nfiles} files / {fmt_size(nbytes)}  "
              f"+{added} ~{changed} -{missing}  ({time.time()-t0:.1f}s)")

    # 重复检测
    dup = detect_dups(con)
    con.commit()
    print(f"[dup ] 发现 {dup} 个重复文件（按大小+首尾哈希）")

    # 重建检索索引
    t1 = time.time()
    con.execute("DELETE FROM search")
    rows = con.execute("""SELECT f.id, f.name, f.rel,
                                 COALESCE(f.note,'') AS note,
                                 COALESCE(group_concat(t.name,' '),'') AS tags,
                                 COALESCE((SELECT group_concat(a.name,' ') FROM archive_entries a
                                            WHERE a.file_id=f.id),'') AS members
                          FROM files f
                          LEFT JOIN file_tags ft ON ft.file_id=f.id
                          LEFT JOIN tags t ON t.id=ft.tag_id
                          WHERE f.present=1 GROUP BY f.id""").fetchall()
    con.executemany("INSERT INTO search(rowid,name,rel,extra) VALUES(?,?,?,?)",
                    [(r["id"], r["name"], r["rel"],
                      " ".join(x for x in (r["note"], r["tags"], r["members"]) if x)) for r in rows])
    con.commit()
    print(f"[fts ] 索引 {len(rows)} 行 ({time.time()-t1:.1f}s)")
    print(f"总计 +{total_added} ~{total_changed} -{total_missing} / {time.time()-t0:.1f}s")


def detect_dups(con) -> int:
    con.execute("UPDATE files SET dup_group=NULL, dup_keep=0, dup_scope=NULL, fhash=NULL WHERE present=1")
    groups = con.execute("""SELECT size, phash, COUNT(*) n, group_concat(id) ids
                            FROM files WHERE present=1 AND size>0 AND phash IS NOT NULL
                            GROUP BY size, phash HAVING n>1""").fetchall()
    ndup = 0
    for g in groups:
        ids = [int(x) for x in g["ids"].split(",")]
        rows = con.execute("SELECT id, rel, source FROM files WHERE id IN (%s)" %
                           ",".join("?" * len(ids)), ids).fetchall()
        pkgs = {scope_key(r["rel"], r["source"]) for r in rows}
        if all(r["source"] in ("cache", "emoticon", "chat_media", "chat_video",
                              "appdata", "business") for r in rows):
            scope = "auto"   # 全在微信自管目录里，不算用户可回收空间
        elif len(pkgs) > 1:
            scope = "cross"
        else:
            scope = "pkg"

        def score(r):
            src_pen = {"msg_file": 0, "business": 1, "appdata": 1, "emoticon": 1,
                       "chat_video": 2, "chat_media": 2, "unknown": 2, "cache": 3}.get(r["source"], 3)
            paren = 1 if "(1)" in r["rel"] else 0
            persist_bonus = -1 if "\\emoticon\\persist" in r["rel"].lower() else 0
            return (src_pen + paren + persist_bonus, len(r["rel"]))
        rows = sorted(rows, key=score)
        keep = rows[0]["id"]
        tag = f"dup:{g['phash'][:8]}"
        for r in rows:
            con.execute("UPDATE files SET dup_group=?, dup_keep=?, dup_scope=? WHERE id=?",
                        (tag, 1 if r["id"] == keep else 0, scope, r["id"]))
            if r["id"] != keep and scope == "cross":
                ndup += 1
    return ndup


# ---------------------------------------------------------------- 查询

# 全局 JSON 模式（由 main 里的 --json 设置）
_JSON = False


def emit(obj):
    """统一 JSON 输出：成功 {"ok":true,...}，失败 {"ok":false,"error":...}"""
    if _JSON:
        print(json.dumps(obj, ensure_ascii=False))
    # 非 JSON 模式由各命令自行 print 表格


def rows_json(con, rows):
    """把文件行转成 projdb 风格的轻量 JSON 对象"""
    out = []
    for r in rows:
        tags = con.execute("SELECT group_concat(t.name,'/') x FROM file_tags ft JOIN tags t "
                           "ON t.id=ft.tag_id WHERE ft.file_id=?", (r["id"],)).fetchone()["x"] or ""
        out.append({
            "id": r["id"], "name": r["name"],
            "path": r["abspath"], "rel": r["rel"],
            "size": r["size"], "kind": r["kind"], "domain": r["domain"],
            "source": r["source"], "mtime": r["mtime"],
            "origin": r["origin"], "confidence": r["confidence"],
            "verified": r["verified"], "note": r["note"],
            "tags": tags.split("/") if tags else [],
        })
    return out


def qfmt(con, rows, limit=None):
    if _JSON:
        emit({"ok": True, "count": len(rows), "files": rows_json(con, rows)})
        return
    data = []
    for r in rows:
        tagtxt = con.execute("SELECT group_concat(t.name,'/') x FROM file_tags ft JOIN tags t "
                             "ON t.id=ft.tag_id WHERE ft.file_id=?", (r["id"],)).fetchone()["x"] or ""
        data.append([
            str(r["id"]), fmt_size(r["size"]), (r["mtime"] or "")[:10],
            r["kind"] or "-", r["domain"] or "-",
            (r["rel"][:64] + "…") if len(r["rel"]) > 65 else r["rel"],
            tagtxt,
        ])
    table(["id", "大小", "日期", "类型", "领域", "路径", "标签"], data,
          ["r", "r", "<", "<", "<", "<", "<"])


def cmd_stat(cfg, args):
    con = connect(cfg)
    n, sz = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM files WHERE present=1").fetchone()
    if _JSON:
        by = {}
        for col in ("source", "kind", "domain"):
            by[col] = {r["k"] or "-": r["n"] for r in con.execute(
                f"SELECT {col} k, COUNT(*) n FROM files WHERE present=1 GROUP BY {col}")}
        dups = con.execute("""SELECT COUNT(*) n, COALESCE(SUM(size),0) s FROM files
                              WHERE present=1 AND dup_group IS NOT NULL AND dup_keep=0
                                AND dup_scope='cross'""").fetchone()
        emit({"ok": True, "total_files": n, "total_bytes": sz,
              "by_source": by["source"], "by_kind": by["kind"], "by_domain": by["domain"],
              "reclaimable_dup_files": dups["n"], "reclaimable_dup_bytes": dups["s"]})
        return
    print(f"资源总数 {n} 个 / {fmt_size(sz)}   数据库 {fmt_size(os.path.getsize(db_path(cfg)))}")
    print()
    for col, title in (("source", "来源"), ("kind", "类型"), ("domain", "领域")):
        print(f"== {title}")
        rows = con.execute(f"""SELECT {col} k, COUNT(*) n, SUM(size) s FROM files
                               WHERE present=1 GROUP BY {col} ORDER BY s DESC""").fetchall()
        table([title, "数量", "体积"],
              [[r["k"] or "-", str(r["n"]), fmt_size(r["s"])] for r in rows],
              ["<", "r", "r"])
        print()
    dups = con.execute("""SELECT COUNT(*) n, SUM(size) s FROM files
                          WHERE present=1 AND dup_group IS NOT NULL AND dup_keep=0
                            AND dup_scope='cross'""").fetchone()
    print(f"== 跨包重复可回收: {dups['n']} 个 / {fmt_size(dups['s'])}")
    inpk = con.execute("""SELECT COUNT(*) n, SUM(size) s FROM files
                          WHERE present=1 AND dup_group IS NOT NULL AND dup_keep=0
                            AND dup_scope='pkg'""").fetchone()
    print(f"== 包内重复（不占用额外空间，仅供了解）: {inpk['n']} 个 / {fmt_size(inpk['s'])}")
    last = con.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()
    if last:
        print(f"== 上次扫描: {last['finished']}  {last['nfiles']} files  {fmt_size(last['nbytes'])}")


def cmd_ls(cfg, args):
    con = connect(cfg)
    w, p = [], []
    if args.kind:
        w.append("f.kind=?"); p.append(args.kind)
    if args.domain:
        w.append("f.domain=?"); p.append(args.domain)
    if args.ext:
        w.append("f.ext=?"); p.append("." + args.ext.lstrip("."))
    if args.source:
        w.append("f.source=?"); p.append(args.source)
    if getattr(args, "origin", None):
        w.append("f.origin=?"); p.append(args.origin)
    if getattr(args, "verified", False):
        w.append("f.verified=1")
    if args.min_size:
        w.append("f.size>=?"); p.append(args.min_size * 1024 * 1024)
    if args.since:
        w.append("f.mtime>=?"); p.append(args.since)
    if args.tag:
        w.append("f.id IN (SELECT ft.file_id FROM file_tags ft JOIN tags t ON t.id=ft.tag_id WHERE t.name=?)")
        p.append(args.tag)
    if args.nodup:
        w.append("(f.dup_group IS NULL OR f.dup_keep=1)")
    sql = "SELECT f.* FROM files f WHERE f.present=1"
    if w:
        sql += " AND " + " AND ".join(w)
    sql += " ORDER BY f.size DESC LIMIT ?"
    p.append(args.n)
    qfmt(con, con.execute(sql, p).fetchall())


def cmd_find(cfg, args):
    con = connect(cfg)
    q = args.query
    if len(q) >= 3:
        rows = con.execute("""SELECT f.* FROM search s JOIN files f ON f.id=s.rowid
                              WHERE search MATCH ? AND f.present=1
                              ORDER BY f.size DESC LIMIT ?""",
                           ('"%s"' % q.replace('"', '""'), args.n)).fetchall()
        if not rows:
            rows = con.execute("""SELECT * FROM files WHERE present=1 AND
                                  (name LIKE ? OR rel LIKE ? OR note LIKE ?)
                                  ORDER BY size DESC LIMIT ?""",
                               (f"%{q}%", f"%{q}%", f"%{q}%", args.n)).fetchall()
    else:
        rows = con.execute("""SELECT * FROM files WHERE present=1 AND
                              (name LIKE ? OR rel LIKE ? OR note LIKE ? OR id IN
                               (SELECT file_id FROM archive_entries WHERE name LIKE ?))
                              ORDER BY size DESC LIMIT ?""",
                           (f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%", args.n)).fetchall()
    qfmt(con, rows)


def cmd_get(cfg, args):
    """对齐 projdb 的 get：<ref> 可以是 id / 文件名 / 相对路径，返回完整卡片"""
    con = connect(cfg)
    ref = str(args.ref)
    r = None
    if ref.isdigit():
        r = con.execute("SELECT * FROM files WHERE id=?", (int(ref),)).fetchone()
    if not r:
        r = con.execute("SELECT * FROM files WHERE name=? OR rel=? LIMIT 1",
                        (ref, ref)).fetchone()
    if not r:
        r = con.execute("SELECT * FROM files WHERE name LIKE ? OR rel LIKE ? LIMIT 1",
                        (f"%{ref}%", f"%{ref}%")).fetchone()
    if not r:
        emit({"ok": False, "error": f"未找到: {ref}"})
        if not _JSON:
            print("未找到", ref)
        return
    obj = rows_json(con, [r])[0]
    obj["dup_group"] = r["dup_group"]
    entries = con.execute("SELECT name,usize,csize,method FROM archive_entries WHERE file_id=?",
                          (r["id"],)).fetchall()
    obj["archive_entries"] = [dict(e) for e in entries]
    if _JSON:
        emit({"ok": True, **obj})
    else:
        for k in ("id", "name", "path", "size", "kind", "domain", "source",
                  "origin", "confidence", "verified", "note", "tags", "dup_group"):
            print(f"{k:14s} {obj[k]}")
        if entries:
            print(f"archive_entries ({len(entries)}):")
            for e in entries[:args.entries]:
                print("  ", e["name"])


def cmd_show(cfg, args):
    con = connect(cfg)
    con.row_factory = sqlite3.Row
    r = con.execute("SELECT * FROM files WHERE id=?", (args.id,)).fetchone()
    if not r:
        print("未找到 id", args.id); return
    for k in r.keys():
        print(f"{k:12s} {r[k]}")
    tags = con.execute("SELECT t.name FROM file_tags ft JOIN tags t ON t.id=ft.tag_id WHERE ft.file_id=?",
                       (args.id,)).fetchall()
    print(f"{'tags':12s} " + " ".join(t["name"] for t in tags))
    sibs = con.execute("SELECT id,rel FROM files WHERE dup_group=? AND id<>?",
                       (r["dup_group"], args.id)).fetchall() if r["dup_group"] else []
    if sibs:
        print("重复项:")
        for s in sibs:
            print(f"  #{s['id']}  {s['rel']}")
    ents = con.execute("SELECT COUNT(*) c, SUM(usize) s FROM archive_entries WHERE file_id=?",
                       (args.id,)).fetchone()
    if ents and ents["c"]:
        print(f"归档内容: {ents['c']} 个条目 / {fmt_size(ents['s'])}")
        for e in con.execute("SELECT name,usize FROM archive_entries WHERE file_id=? LIMIT ?",
                             (args.id, args.entries)).fetchall():
            print(f"   {fmt_size(e['usize']):>9}  {e['name']}")


def norm_name(s: str) -> str:
    """归一化包名：去扩展名、去 (1) 之类的副本后缀、去空格。"""
    s = os.path.splitext(s)[0]
    s = re.sub(r"\(\d+\)", "", s)
    s = re.sub(r"^\d+[\.\-_ ]+", "", s)
    return re.sub(r"\s+", "", s).lower()


def detect_expanded_pairs(con):
    """找出「压缩包 + 已解压目录」的成对情况：这是最容易白白多占一倍空间的地方。"""
    zips = con.execute("""SELECT id, rel, size, name FROM files
                          WHERE present=1 AND kind='archive' AND ext='.zip'""").fetchall()
    dirs = {}
    for r in con.execute("""SELECT rel, COUNT(*) n, SUM(size) s FROM files
                            WHERE present=1 AND source='msg_file' GROUP BY rel"""):
        segs = r["rel"].split("\\")
        if segs[0].lower().startswith("wxid_"):
            segs = segs[1:]
        # msg\file\2026-11\<包>\...  → 包在 segs[3]
        if len(segs) < 5:
            continue
        pkg = segs[3]
        if os.path.splitext(pkg)[1]:   # 这一层是文件，不是目录
            continue
        d = dirs.setdefault(norm_name(pkg), {"n": 0, "s": 0,
                                             "dir": "\\".join(r["rel"].split("\\")[:5]),
                                             "files": 0})
        d["n"] += 1
        d["s"] += r["s"]
        d["files"] += r["n"]
    pairs = []
    for z in zips:
        stem = norm_name(z["name"])
        d = dirs.get(stem)
        if not d:
            continue
        ents = con.execute("SELECT COUNT(*) FROM archive_entries WHERE file_id=?", (z["id"],)).fetchone()[0]
        pairs.append({
            "zip_id": z["id"], "zip_rel": z["rel"], "zip_size": z["size"],
            "dir": d["dir"], "dir_files": d["files"], "dir_size": d["s"], "entries": ents,
        })
    return pairs


def detect_expanded_pairs(con):
    """找出「压缩包 + 已解压目录」的成对情况：最容易白白多占一倍空间的地方。"""
    zips = con.execute("""SELECT id, rel, size, name FROM files
                          WHERE present=1 AND kind='archive' AND ext='.zip'""").fetchall()
    dirs = {}
    for r in con.execute("""SELECT rel, COUNT(*) n, SUM(size) s FROM files
                            WHERE present=1 AND source='msg_file' GROUP BY rel"""):
        segs = r["rel"].split("\\")
        if segs[0].lower().startswith("wxid_"):
            segs = segs[1:]
        if len(segs) < 5:
            continue
        pkg = segs[3]
        if os.path.splitext(pkg)[1]:   # 这一层是文件，不是目录
            continue
        d = dirs.setdefault(norm_name(pkg), {"n": 0, "s": 0,
                                             "dir": "\\".join(segs[:4]),
                                             "files": 0, "zips": []})
        d["n"] += 1
        d["s"] += r["s"]
        d["files"] += r["n"]
    for z in zips:
        d = dirs.get(norm_name(z["name"]))
        if d:
            d["zips"].append(z)
    pairs = []
    for d in dirs.values():
        if not d["zips"]:
            continue
        z = d["zips"][0]      # 同目录多份压缩包只算一组的身份
        ents = con.execute("SELECT COUNT(*) FROM archive_entries WHERE file_id=?",
                           (z["id"],)).fetchone()[0]
        pairs.append({
            "zip_id": z["id"], "zip_rel": z["rel"], "zip_size": z["size"],
            "zip_copies": len(d["zips"]),
            "dir": d["dir"], "dir_files": d["files"], "dir_size": d["s"], "entries": ents,
        })
    return pairs


def cmd_pairs(cfg, args):
    con = connect(cfg)
    pairs = detect_expanded_pairs(con)
    pairs.sort(key=lambda p: -p["dir_size"])
    waste = sum(p["dir_size"] for p in pairs)
    table(["id", "压缩包", "包内条目", "解压目录", "目录文件数", "目录体积"],
          [[f"#{p['zip_id']}", fmt_size(p["zip_size"]) + ("*" if p["zip_copies"] > 1 else ""),
            str(p["entries"]), p["dir"].split("\\")[-1][:40],
            str(p["dir_files"]), fmt_size(p["dir_size"])]
           for p in pairs],
          ["r", "r", "r", "<", "r", "r"])
    print(f"\n压缩包 + 解压目录并存：{len(pairs)} 组，解压目录合计 {fmt_size(waste)}")
    if any(p["zip_copies"] > 1 for p in pairs):
        print("* 表示这个目录同时存在多份压缩包副本")
    print("（解压目录内容与压缩包重复，保留其一即可）")


def cmd_dup(cfg, args):
    con = connect(cfg)
    scope = "dup_scope='cross'" if not args.all else "1=1"
    groups = con.execute(f"""SELECT dup_group, COUNT(*) n, SUM(size) s, MAX(size) unit
                            FROM files WHERE present=1 AND dup_group IS NOT NULL AND {scope}
                            GROUP BY dup_group HAVING n>1 ORDER BY s DESC LIMIT ?""",
                        (args.n,)).fetchall()
    waste = 0
    for g in groups:
        rows = con.execute("SELECT id,rel,size,dup_keep,source,dup_scope FROM files WHERE dup_group=?",
                           (g["dup_group"],)).fetchall()
        w = g["s"] - g["unit"] if rows[0]["dup_scope"] == "cross" else 0
        waste += w
        print(f"\n[{g['dup_group']}] {g['n']} 份 · 单份 {fmt_size(g['unit'])} · "
              f"{'可省 ' + fmt_size(w) if w else '包内重复，无额外占用'}")
        for r in rows:
            print(f"   {'KEEP' if r['dup_keep'] else 'DROP'}  #{r['id']:<5} {fmt_size(r['size']):>9}  {r['rel']}")
    print(f"\n合计可回收（跨包重复副本）: {fmt_size(waste)}")


def cmd_items(cfg, args):
    """按「一次收发」的粒度聚合，看到真正的资源条目而不是散文件。"""
    con = connect(cfg)
    rows = con.execute("""SELECT id, rel, name, size, domain, kind, mtime, source,
                                 dup_keep, dup_group
                          FROM files WHERE present=1""").fetchall()
    agg = {}
    for r in rows:
        key = package_of(r["rel"], r["source"])
        a = agg.setdefault(key, {"n": 0, "s": 0, "domains": set(), "kinds": set(),
                                 "mtime": "", "source": r["source"], "top": None,
                                 "top_size": -1})
        a["n"] += 1
        a["s"] += r["size"]
        a["domains"].add(r["domain"])
        a["kinds"].add(r["kind"])
        a["mtime"] = max(a["mtime"], r["mtime"] or "")
        if r["size"] > a["top_size"]:
            a["top_size"] = r["size"]
            a["top"] = r["name"]

    order = sorted(agg.items(), key=lambda kv: -kv[1]["s"])
    picked = []
    for key, a in order:
        if args.domain and args.domain not in a["domains"]:
            continue
        if args.min_size and a["s"] < args.min_size * 1024 * 1024:
            continue
        label = key.split("\\")[-1]
        top = a["top"] or ""
        if a["n"] > 1 and top:
            stem = os.path.splitext(top)[0]
            label = stem if a["top_size"] >= a["s"] * 0.95 else label + "\\"
        picked.append([str(a["n"]), fmt_size(a["s"]), a["mtime"][:10],
                       "/".join(sorted(a["domains"]))[:18],
                       "/".join(sorted(a["kinds"]))[:14],
                       label[:52], a["source"]])
        if len(picked) >= args.n:
            break
    table(["文件", "合计", "最新", "领域", "类型", "条目", "来源"], picked,
          ["r", "r", "<", "<", "<", "<", "<"])


def cmd_bundles(cfg, args):
    con = connect(cfg)
    rows = con.execute("""SELECT f.id, f.name, f.rel, f.size, COUNT(a.id) n, SUM(a.usize) us
                          FROM files f JOIN archive_entries a ON a.file_id=f.id
                          WHERE f.present=1 GROUP BY f.id HAVING n>=? ORDER BY f.size DESC""",
                       (args.min_entries,)).fetchall()
    table(["id", "体积", "条目数", "解压后", "包名"],
          [[str(r["id"]), fmt_size(r["size"]), str(r["n"]), fmt_size(r["us"]),
            r["name"][:56]] for r in rows],
          ["r", "r", "r", "r", "<"])


# ---------------------------------------------------------------- 标签 / 备注

def cmd_tag(cfg, args):
    con = connect(cfg)
    if args.action == "ls":
        rows = con.execute("""SELECT t.id,t.name,COUNT(ft.file_id) n,SUM(f.size) s
                              FROM tags t LEFT JOIN file_tags ft ON ft.tag_id=t.id
                              LEFT JOIN files f ON f.id=ft.file_id AND f.present=1
                              GROUP BY t.id ORDER BY t.name""").fetchall()
        table(["id", "标签", "文件数", "体积"],
              [[str(r["id"]), r["name"], str(r["n"] or 0), fmt_size(r["s"] or 0)] for r in rows],
              ["r", "<", "r", "r"])
        return

    ids = [int(x) for x in args.ids.split(",")] if args.ids else []
    if args.query:
        q = "%" + args.query + "%"
        ids += [r["id"] for r in con.execute(
            "SELECT id FROM files WHERE present=1 AND (name LIKE ? OR rel LIKE ?)", (q, q))]
    if not ids:
        print("需要 --ids 或 --query"); return

    if args.action in ("add", "rm"):
        con.execute("INSERT OR IGNORE INTO tags(name,created) VALUES(?,?)", (args.tag, now_iso()))
        tid = con.execute("SELECT id FROM tags WHERE name=?", (args.tag,)).fetchone()["id"]
        for fid in ids:
            if args.action == "add":
                con.execute("INSERT OR IGNORE INTO file_tags(file_id,tag_id) VALUES(?,?)", (fid, tid))
            else:
                con.execute("DELETE FROM file_tags WHERE file_id=? AND tag_id=?", (fid, tid))
        con.commit()
        print(f"{args.action} {args.tag}: {len(ids)} 个文件")


def cmd_note(cfg, args):
    con = connect(cfg)
    con.execute("UPDATE files SET note=?, origin='human', verified=1 WHERE id=?",
                (args.text, args.id))
    con.commit()
    print(f"#{args.id} 备注已更新（origin=human, verified=1）")


def cmd_set(cfg, args):
    """写判断字段。默认 origin=ai；--human 时按人工处理。
    保护规则：origin='human' 的字段不被 AI 覆盖，除非显式 --force。"""
    con = connect(cfg)
    r = con.execute("SELECT origin FROM files WHERE id=?", (args.id,)).fetchone()
    if not r:
        print("未找到 id", args.id); return
    origin = "human" if args.human else "ai"
    if origin == "ai" and r["origin"] == "human" and not args.force:
        print(f"#{args.id} 已有人工判断（origin=human），AI 不覆盖；如要强制请加 --force")
        return
    fields = []
    vals = []
    if args.note is not None:
        fields.append("note=?"); vals.append(args.note)
    if args.domain is not None:
        fields.append("domain=?"); vals.append(args.domain)
    if args.confidence is not None:
        fields.append("confidence=?"); vals.append(args.confidence)
    if args.verified is not None:
        fields.append("verified=?"); vals.append(args.verified)
    if not fields:
        print("需要至少写一个字段：--note / --domain / --confidence / --verified"); return
    fields.append("origin=?"); vals.append(origin)
    vals.append(args.id)
    con.execute(f"UPDATE files SET {', '.join(fields)} WHERE id=?", vals)
    con.commit()
    print(f"#{args.id} 已更新 origin={origin}")


# ---------------------------------------------------------------- 测试归档

def cmd_stash(cfg, args):
    con = connect(cfg)
    dest = args.to
    if not os.path.isabs(dest):
        dest = os.path.join(HERE, dest)
    ids = [int(x) for x in args.ids.split(",")]
    copied = 0
    for fid in ids:
        r = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        if not r:
            print(f"  ! 无此 id {fid}"); continue
        if not os.path.isfile(r["abspath"]):
            print(f"  ! 源文件缺失 {r['abspath']}"); continue
        outdir = os.path.join(dest, r["domain"] or "unsorted", (r["mtime"] or "")[:7] or "unknown")
        os.makedirs(outdir, exist_ok=True)
        name = r["name"]
        target = os.path.join(outdir, name)
        stem, ext = os.path.splitext(name)
        i = 1
        while os.path.exists(target):
            target = os.path.join(outdir, f"{stem}__{r['id']}{ext}")
            i += 1
        shutil.copy2(r["abspath"], target)
        ok = partial_hash(target, os.path.getsize(target)) == r["phash"]
        copied += 1
        print(f"  {'OK ' if ok else 'BAD'} #{fid} {fmt_size(r['size']):>9} -> {os.path.relpath(target, dest)}")
    print(f"测试归档完成: {copied} 个 -> {dest}（原文件未改动）")


# ---------------------------------------------------------------- 报表

def cmd_report(cfg, args):
    con = connect(cfg)
    rdir = cfg.get("reports", "reports")
    rdir = rdir if os.path.isabs(rdir) else os.path.join(HERE, rdir)
    os.makedirs(rdir, exist_ok=True)

    n, sz = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM files WHERE present=1").fetchone()
    dups = con.execute("""SELECT COUNT(*) n, COALESCE(SUM(size),0) s FROM files
                          WHERE present=1 AND dup_group IS NOT NULL AND dup_keep=0
                            AND dup_scope='cross'""").fetchone()
    appdb = con.execute("SELECT COALESCE(SUM(size),0) s FROM files WHERE present=1 AND source='appdata'").fetchone()["s"]

    L = []
    L.append("# 本地资源总览")
    L.append("")
    L.append(f"- 生成时间：{now_iso()}")
    L.append(f"- 数据库：`{db_path(cfg)}`")
    L.append(f"- 资源：**{n}** 个 / **{fmt_size(sz)}**")
    L.append(f"- 重复副本可回收：**{fmt_size(dups['s'])}**（{dups['n']} 个）")
    L.append(f"- 微信自身数据（db/config/表情缓存）：{fmt_size(appdb)}")
    L.append("")
    L.append("> 扫描是只读的：不移动、不改名、不删除任何原始文件。")
    L.append("")

    def dist(col, title):
        L.append(f"## {title}")
        L.append("")
        L.append("| " + title + " | 数量 | 体积 |")
        L.append("|---|---:|---:|")
        for r in con.execute(f"""SELECT {col} k, COUNT(*) n, SUM(size) s FROM files
                                 WHERE present=1 GROUP BY {col} ORDER BY s DESC"""):
            L.append(f"| {r['k'] or '-'} | {r['n']} | {fmt_size(r['s'])} |")
        L.append("")
    dist("source", "来源")
    dist("kind", "类型")
    dist("domain", "领域")

    L.append("## 大文件 Top 40")
    L.append("")
    L.append("| # | 体积 | 日期 | 领域 | 文件 |")
    L.append("|---:|---:|---|---|---|")
    for r in con.execute("""SELECT id,size,mtime,domain,rel FROM files WHERE present=1
                            AND (dup_group IS NULL OR dup_keep=1)
                            ORDER BY size DESC LIMIT 40"""):
        L.append(f"| {r['id']} | {fmt_size(r['size'])} | {(r['mtime'] or '')[:10]} | {r['domain']} | `{r['rel']}` |")
    L.append("")

    L.append("## 重复文件组（可回收空间）")
    L.append("")
    L.append("只列跨包重复：同一开发包内部的同名文件不算可回收空间。")
    L.append("")
    cnt = 0
    for g in con.execute("""SELECT dup_group, COUNT(*) n, SUM(size) s, MAX(size) unit
                            FROM files WHERE present=1 AND dup_group IS NOT NULL
                              AND dup_scope='cross'
                            GROUP BY dup_group HAVING n>1 ORDER BY s DESC LIMIT 40"""):
        rows = con.execute("SELECT id,rel,dup_keep FROM files WHERE dup_group=?",
                           (g["dup_group"],)).fetchall()
        L.append(f"### {g['dup_group']} · {g['n']} 份 · 可省 {fmt_size(g['s'] - g['unit'])}")
        for r in rows:
            L.append(f"- {'**保留**' if r['dup_keep'] else '可删'} `#{r['id']}` `{r['rel']}`")
        L.append("")
        cnt += 1
    if not cnt:
        L.append("（无）")
        L.append("")

    L.append("## 压缩包与解压目录并存")
    L.append("")
    pairs = detect_expanded_pairs(con)
    pairs.sort(key=lambda p: -p["dir_size"])
    if pairs:
        L.append("| 压缩包 | 包内条目 | 解压目录 | 目录文件数 | 目录体积 |")
        L.append("|---|---:|---|---:|---:|")
        for p in pairs:
            L.append(f"| #{p['zip_id']} `{p['zip_rel']}` | {p['entries']} | "
                     f"`{p['dir']}` | {p['dir_files']} | {fmt_size(p['dir_size'])} |")
        L.append("")
        L.append(f"解压目录合计 {fmt_size(sum(p['dir_size'] for p in pairs))}，"
                 "与压缩包内容重复，可只保留其一。")
    else:
        L.append("（无）")
    L.append("")

    L.append("## 资源条目（按一次收发聚合，Top 30）")
    L.append("")
    L.append("| 文件数 | 合计 | 最新 | 领域 | 条目 |")
    L.append("|---:|---:|---|---|---|")
    rows = con.execute("""SELECT id, rel, name, size, domain, kind, mtime, source FROM files
                          WHERE present=1""").fetchall()
    agg = {}
    for r in rows:
        key = package_of(r["rel"], r["source"])
        a = agg.setdefault(key, {"n": 0, "s": 0, "dom": r["domain"], "mtime": "",
                                 "top": "", "top_size": -1})
        a["n"] += 1
        a["s"] += r["size"]
        a["mtime"] = max(a["mtime"], r["mtime"] or "")
        if r["size"] > a["top_size"]:
            a["top_size"] = r["size"]
            a["top"] = r["name"]
    for key, a in sorted(agg.items(), key=lambda kv: -kv[1]["s"])[:30]:
        label = a["top"] if a["n"] == 1 else (key.split("\\")[-1] + "\\")
        L.append(f"| {a['n']} | {fmt_size(a['s'])} | {a['mtime'][:10]} | {a['dom']} | `{label}` |")
    L.append("")

    L.append("## 压缩包 / 安装包清单")
    L.append("")
    L.append("| # | 体积 | 条目 | 内容解压后 | 包 |")
    L.append("|---:|---:|---:|---:|---|")
    for r in con.execute("""SELECT f.id, f.size, f.name, f.rel, COUNT(a.id) n, SUM(a.usize) us
                            FROM files f LEFT JOIN archive_entries a ON a.file_id=f.id
                            WHERE f.present=1 AND f.kind='archive'
                            GROUP BY f.id ORDER BY f.size DESC"""):
        L.append(f"| {r['id']} | {fmt_size(r['size'])} | {r['n']} | {fmt_size(r['us'] or 0)} | `{r['name'] or r['rel']}` |")
    L.append("")

    L.append("## 缓存 / 可重建文件")
    L.append("")
    for label, cond in (("微信缓存目录", "source='cache'"),
                        ("表情包缓存", "source='emoticon'"),
                        ("编译产物/中间文件", "kind IN ('build')"),
                        ("缩略图", "kind='thumb'")):
        r = con.execute(f"SELECT COUNT(*) n, COALESCE(SUM(size),0) s FROM files WHERE present=1 AND {cond}").fetchone()
        L.append(f"- {label}：{r['n']} 个 / {fmt_size(r['s'])}")
    L.append("")

    L.append("## 待整理")
    L.append("")
    r = con.execute("SELECT COUNT(*) n FROM files WHERE present=1 AND domain='unsorted'").fetchone()
    L.append(f"- 未归类：{r['n']} 个")
    r = con.execute("SELECT COUNT(*) n FROM files WHERE present=1 AND ext=''").fetchone()
    L.append(f"- 无扩展名（微信附件碎片）：{r['n']} 个")
    r = con.execute("SELECT COUNT(*) n FROM files WHERE present=1 AND note IS NOT NULL AND note<>''").fetchone()
    L.append(f"- 已有备注：{r['n']} 个")
    r = con.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    L.append(f"- 标签：{r} 个")
    L.append("")
    r = con.execute("SELECT COUNT(*) n FROM files WHERE present=1 AND date(mtime)>=?", 
                    ((datetime.now() - timedelta(days=30)).isoformat()[:10],)).fetchone()
    L.append("## 近 30 天新增：{} 个".format(r["n"]))
    L.append("")

    # 备份状态
    bk = cfg.get("backup") or {}
    tgts = bk.get("targets") or []
    if tgts:
        L.append("## 系统备份")
        L.append("")
        for t in tgts:
            st = os.path.join(t, "status.json")
            if not os.path.isfile(st):
                L.append(f"- `{t}`：尚未备份")
                continue
            try:
                with open(st, encoding="utf-8") as fh:
                    s = json.load(fh)
            except (OSError, json.JSONDecodeError):
                L.append(f"- `{t}`：状态文件读不出来")
                continue
            L.append(f"- `{t}`：最近 {s.get('last_run')} · "
                     f"快照 {s.get('snapshot')} · {fmt_size(s.get('size'))} · "
                     f"{s.get('db_files')} 个文件 · integrity={s.get('integrity')}")
            if s.get("warning"):
                L.append(f"  - 警告：{s['warning']}")
            snapdir = os.path.join(t, "snapshots")
            if os.path.isdir(snapdir):
                fresh = [n for n in os.listdir(snapdir) if not n.endswith(".tmp")]
                L.append(f"  - 现存 {len(fresh)} 份快照")
        L.append(f"- 频率：每 {bk.get('interval_hours', 6)} 小时，"
                 f"保留近 {bk.get('keep_recent_days', 3)} 天 + 每天一份，"
                 f"上限 {bk.get('max_snapshots', 40)} 份")
        L.append("")

    out = os.path.join(rdir, "资源总览.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("报表已生成:", out, f"({len(L)} 行)")


# ---------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser(prog="res.py", description="本地资源数据库")
    ap.add_argument("--json", action="store_true", help="统一输出 {ok:true,...} / {ok:false,error}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="初始化数据库与根目录")

    ro = sub.add_parser("root", help="管理扫描根目录（可随时加新目录）")
    ro.add_argument("action", choices=["ls", "add", "rm"])
    ro.add_argument("label", nargs="?")
    ro.add_argument("--path")

    sc = sub.add_parser("scan", help="扫描建库（增量）")
    sc.add_argument("-v", "--verbose", action="store_true")
    sc.add_argument("--full", action="store_true", help="强制重算所有文件的分类与哈希")

    sub.add_parser("stat", help="总体统计")

    ls = sub.add_parser("ls", help="按条件列出")
    ls.add_argument("--kind"); ls.add_argument("--domain"); ls.add_argument("--ext")
    ls.add_argument("--source"); ls.add_argument("--min-size", type=float)
    ls.add_argument("--origin", help="按判断来源筛：scan/human/ai")
    ls.add_argument("--verified", action="store_true", help="只看人工核验过的")
    ls.add_argument("--since"); ls.add_argument("--tag"); ls.add_argument("--nodup", action="store_true")
    ls.add_argument("-n", type=int, default=50)

    fd = sub.add_parser("find", help="全文检索（文件名/路径/备注/标签/包内条目）")
    fd.add_argument("query"); fd.add_argument("-n", type=int, default=50)

    gt = sub.add_parser("get", help="完整卡片（ref 可为 id/文件名/相对路径，对齐 projdb）")
    gt.add_argument("ref"); gt.add_argument("--entries", type=int, default=20)

    sh = sub.add_parser("show", help="单条详情")
    sh.add_argument("id", type=int); sh.add_argument("--entries", type=int, default=20)

    dp = sub.add_parser("dup", help="重复文件组")
    dp.add_argument("-n", type=int, default=30)
    dp.add_argument("--all", action="store_true", help="包含包内重复")

    sub.add_parser("pairs", help="压缩包与解压目录并存的情况")

    bd = sub.add_parser("bundles", help="压缩包清单")
    bd.add_argument("--min-entries", type=int, default=1)

    it = sub.add_parser("items", help="按条目（一次收发/一个包）聚合查看")
    it.add_argument("--domain"); it.add_argument("--min-size", type=float)
    it.add_argument("-n", type=int, default=60)

    tg = sub.add_parser("tag", help="标签管理")
    tg.add_argument("action", choices=["ls", "add", "rm"])
    tg.add_argument("tag", nargs="?")
    tg.add_argument("--ids"); tg.add_argument("--query")

    nt = sub.add_parser("note", help="写备注（人工判断，标记 origin=human）")
    nt.add_argument("id", type=int); nt.add_argument("text")

    stp = sub.add_parser("set", help="写判断字段（默认 origin=ai，保护人工字段）")
    stp.add_argument("id", type=int)
    stp.add_argument("--note"); stp.add_argument("--domain")
    stp.add_argument("--confidence", type=float)
    stp.add_argument("--verified", type=int, choices=[0, 1])
    stp.add_argument("--human", action="store_true", help="按人工判断写入")
    stp.add_argument("--force", action="store_true", help="强制覆盖人工字段")

    st = sub.add_parser("stash", help="测试性复制归档（不动原文件）")
    st.add_argument("ids"); st.add_argument("--to", required=True)

    sub.add_parser("report", help="生成 Markdown 报表")

    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    global _JSON
    _JSON = getattr(args, "json", False)
    cfg = load_cfg()
    fn = globals()["cmd_" + args.cmd]
    try:
        fn(cfg, args)
    except Exception as e:
        emit({"ok": False, "error": f"{type(e).__name__}: {e}"})
        if not _JSON:
            raise


if __name__ == "__main__":
    main()
