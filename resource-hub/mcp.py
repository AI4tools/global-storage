# -*- coding: utf-8 -*-
"""
mcp.py — resource-hub 的 MCP stdio 服务
协议与 projdb 一致（JSON-RPC 2.0 / 2024-11-05），日志走 stderr。

接入配置：
{
  "mcpServers": {
    "resource-hub": {
      "command": "python",
      "args": ["<绝对路径>/resource-hub/mcp.py"]
    }
  }
}
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import res as hub  # noqa: E402

hub._JSON = True

TOOLS = [
    {
        "name": "find_files",
        "description": "按关键词检索文件：文件名/路径/备注/标签/压缩包内条目。返回 id、文件名、路径、大小、类型、领域。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索词，如「读写器」「论文」「JNative.jar」"},
                "limit": {"type": "integer", "default": 20},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_file",
        "description": "取一个文件的完整卡片：绝对路径、大小、时间、类型、领域、来源、判断字段、标签、压缩包内部条目。",
        "inputSchema": {
            "type": "object",
            "properties": {"ref": {"type": "string", "description": "id / 文件名 / 相对路径"}},
            "required": ["ref"],
        },
    },
    {
        "name": "list_files",
        "description": "按条件列文件（kind/domain/source/origin/最小大小）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string"},
                "domain": {"type": "string"},
                "source": {"type": "string"},
                "origin": {"type": "string", "description": "scan/human/ai"},
                "min_size_mb": {"type": "number"},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "tag_file",
        "description": "给文件加/删标签。人工操作会标记 origin=human。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "文件 id"},
                "tag": {"type": "string"},
                "action": {"type": "string", "enum": ["add", "rm"], "default": "add"},
            },
            "required": ["ref", "tag"],
        },
    },
    {
        "name": "note_file",
        "description": "给文件写备注（人工判断，标记 origin=human, verified=1）。AI 不覆盖已有人工字段。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "文件 id"},
                "text": {"type": "string"},
            },
            "required": ["ref", "text"],
        },
    },
    {
        "name": "stats",
        "description": "资源库总览：文件数、体积、按来源/类型/领域分布、可回收重复空间。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def out(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def result(id_, res):
    out({"jsonrpc": "2.0", "id": id_, "result": res})


def error(id_, code, msg):
    out({"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": msg}})


def text_content(text):
    return {"content": [{"type": "text", "text": text}]}


def resolve(con, ref):
    """把 ref 解析成文件 id"""
    if str(ref).isdigit():
        return int(ref)
    r = con.execute("SELECT id FROM files WHERE name=? OR rel=? LIMIT 1", (ref, ref)).fetchone()
    if not r:
        r = con.execute("SELECT id FROM files WHERE name LIKE ? OR rel LIKE ? LIMIT 1",
                        (f"%{ref}%", f"%{ref}%")).fetchone()
    return r["id"] if r else None


def call_tool(cfg, name, args):
    con = hub.connect(cfg)
    if name == "find_files":
        q = args.get("query", "")
        limit = int(args.get("limit", 20))
        # 复用 hub.find 的查询逻辑：>=3 字走 FTS，否则 LIKE（含包内条目）
        if len(q) >= 3:
            rows = con.execute("""SELECT f.* FROM search s JOIN files f ON f.id=s.rowid
                                  WHERE search MATCH ? AND f.present=1
                                  ORDER BY f.size DESC LIMIT ?""",
                               ('"%s"' % q.replace('"', '""'), limit)).fetchall()
            if not rows:
                rows = con.execute("""SELECT * FROM files WHERE present=1 AND
                                      (name LIKE ? OR rel LIKE ? OR note LIKE ?)
                                      ORDER BY size DESC LIMIT ?""",
                                   (f"%{q}%", f"%{q}%", f"%{q}%", limit)).fetchall()
        else:
            rows = con.execute("""SELECT * FROM files WHERE present=1 AND
                                  (name LIKE ? OR rel LIKE ? OR note LIKE ? OR id IN
                                   (SELECT file_id FROM archive_entries WHERE name LIKE ?))
                                  ORDER BY size DESC LIMIT ?""",
                               (f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%", limit)).fetchall()
        return {"ok": True, "count": len(rows), "files": hub.rows_json(con, rows)}

    if name == "get_file":
        fid = resolve(con, args.get("ref", ""))
        if not fid:
            return {"ok": False, "error": "未找到文件"}
        r = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        obj = hub.rows_json(con, [r])[0]
        entries = con.execute("SELECT name,usize,csize,method FROM archive_entries WHERE file_id=?",
                              (fid,)).fetchall()
        obj["archive_entries"] = [dict(e) for e in entries]
        return {"ok": True, **obj}

    if name == "list_files":
        w, p = ["present=1"], []
        for col in ("kind", "domain", "source", "origin"):
            if args.get(col):
                w.append(f"{col}=?"); p.append(args[col])
        if args.get("min_size_mb") is not None:
            w.append("size>=?"); p.append(float(args["min_size_mb"]) * 1024 * 1024)
        limit = int(args.get("limit", 20))
        p.append(limit)
        rows = con.execute(f"SELECT * FROM files WHERE {' AND '.join(w)} ORDER BY size DESC LIMIT ?",
                           p).fetchall()
        return {"ok": True, "count": len(rows), "files": hub.rows_json(con, rows)}

    if name == "tag_file":
        fid = resolve(con, args.get("ref", ""))
        if not fid:
            return {"ok": False, "error": "未找到文件"}
        tag = args.get("tag", "")
        action = args.get("action", "add")
        con.execute("INSERT OR IGNORE INTO tags(name,created) VALUES(?,?)", (tag, hub.now_iso()))
        tid = con.execute("SELECT id FROM tags WHERE name=?", (tag,)).fetchone()["id"]
        if action == "add":
            con.execute("INSERT OR IGNORE INTO file_tags(file_id,tag_id) VALUES(?,?)", (fid, tid))
        else:
            con.execute("DELETE FROM file_tags WHERE file_id=? AND tag_id=?", (fid, tid))
        con.execute("UPDATE files SET origin='human', verified=1 WHERE id=?", (fid,))
        con.commit()
        return {"ok": True, "id": fid, "tag": tag, "action": action}

    if name == "note_file":
        fid = resolve(con, args.get("ref", ""))
        if not fid:
            return {"ok": False, "error": "未找到文件"}
        r = con.execute("SELECT origin FROM files WHERE id=?", (fid,)).fetchone()
        if r["origin"] == "human":
            return {"ok": False, "error": "已有人工判断，MCP 不覆盖；请用 CLI set --force"}
        con.execute("UPDATE files SET note=?, origin='ai', confidence=0.8 WHERE id=?",
                    (args.get("text", ""), fid))
        con.commit()
        return {"ok": True, "id": fid, "origin": "ai"}

    if name == "stats":
        n, sz = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM files WHERE present=1").fetchone()
        by = {}
        for col in ("source", "kind", "domain"):
            by[col] = {r["k"] or "-": r["n"] for r in con.execute(
                f"SELECT {col} k, COUNT(*) n FROM files WHERE present=1 GROUP BY {col}")}
        dups = con.execute("""SELECT COUNT(*) n, COALESCE(SUM(size),0) s FROM files
                              WHERE present=1 AND dup_group IS NOT NULL AND dup_keep=0
                                AND dup_scope='cross'""").fetchone()
        return {"ok": True, "total_files": n, "total_bytes": sz, "by": by,
                "reclaimable_dup_files": dups["n"], "reclaimable_dup_bytes": dups["s"]}

    return {"ok": False, "error": f"unknown tool: {name}"}


def main():
    cfg = hub.load_cfg()
    log("resource-hub MCP ready")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            error(None, -32700, "parse error")
            continue
        method = req.get("method", "")
        id_ = req.get("id")
        if method == "initialize":
            result(id_, {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "resource-hub", "version": "1.0.0"},
            })
        elif method in ("notifications/initialized", "initialized"):
            pass
        elif method == "ping":
            result(id_, {})
        elif method == "tools/list":
            result(id_, {"tools": TOOLS})
        elif method == "tools/call":
            params = req.get("params", {})
            name = params.get("name", "")
            args_ = params.get("arguments", {})
            try:
                r = call_tool(cfg, name, args_)
                result(id_, text_content(json.dumps(r, ensure_ascii=False)))
            except Exception as e:
                result(id_, text_content(json.dumps(
                    {"ok": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)))
        else:
            error(id_, -32601, f"method not found: {method}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
