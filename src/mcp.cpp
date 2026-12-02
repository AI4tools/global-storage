// projdb/mcp.cpp —— MCP stdio server（让 opencode/Claude 等直接调用索引库）
// 协议：JSON-RPC 2.0，每行一个消息，stdout 只放协议帧，日志走 stderr
#include "app.hpp"
#include "textproc.hpp"
#include "common.hpp"
#include "json.hpp"

#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <iostream>
#include <string>

namespace projdb {

static void write_msg(const Json& j) {
    std::string s = j.dump(-1);
    std::fwrite(s.data(), 1, s.size(), stdout);
    std::fputc('\n', stdout);
    std::fflush(stdout);
}

static void write_result(const Json& id, Json result) {
    Json j = Json::object();
    j["jsonrpc"] = "2.0";
    j["id"] = id;
    j["result"] = result;
    write_msg(j);
}

static void write_error(const Json& id, int code, const std::string& msg) {
    Json err = Json::object();
    err["code"] = (int64_t)code;
    err["message"] = msg;
    Json j = Json::object();
    j["jsonrpc"] = "2.0";
    j["id"] = id;
    j["error"] = err;
    write_msg(j);
}

static Json text_content(const std::string& text) {
    Json c = Json::object();
    c["type"] = "text";
    c["text"] = text;
    Json arr = Json::array();
    arr.push(c);
    Json res = Json::object();
    res["content"] = arr;
    return res;
}

// ───────────────── 工具实现 ─────────────────
static std::string tool_find(Db& db, const Json& args) {
    std::string q = args.has("query") ? args["query"].as_str() : "";
    int limit = args.has("limit") ? (int)args["limit"].as_int(10) : 10;
    if (q.empty()) return "错误：query 不能为空";

    std::string mq = build_fts_query(q);
    std::string out;
    int n = 0;
    if (!mq.empty()) {
        auto run_fts = [&](const std::string& expr) {
            return db.query_params(
                "SELECT p.id,p.name,p.path,p.kind,p.purpose FROM project_fts JOIN project p "
                "ON p.id=project_fts.rowid WHERE project_fts MATCH ? AND p.status!='deleted' "
                "ORDER BY bm25(project_fts) LIMIT ?", {expr, std::to_string(limit)});
        };
        auto r = run_fts(mq);
        if (r.size() == 0 && mq.find(" AND ") != std::string::npos)
            r = run_fts(replace_all(mq, " AND ", " OR "));
        for (size_t i = 0; i < r.size(); ++i, ++n)
            out += "[" + std::to_string(r.get_int(i, "id")) + "] " + r.get(i, "name") +
                   " (" + r.get(i, "kind") + ") — " + r.get(i, "purpose") + "\n    " + r.get(i, "path") + "\n";
    }
    if (n == 0) {
        std::string like = "%" + sql_like_escape(q) + "%";
        auto r = db.query_params(
            "SELECT id,name,path,kind,purpose FROM project WHERE status!='deleted' AND "
            "(name LIKE ? ESCAPE '\\' OR purpose LIKE ? ESCAPE '\\' OR path LIKE ? ESCAPE '\\') LIMIT ?",
            {like, like, like, std::to_string(limit)});
        for (size_t i = 0; i < r.size(); ++i, ++n)
            out += "[" + std::to_string(r.get_int(i, "id")) + "] " + r.get(i, "name") +
                   " — " + r.get(i, "purpose") + "\n    " + r.get(i, "path") + "\n";
    }
    return n ? out : ("没有匹配「" + q + "」的项目。");
}

static std::string tool_get(Db& db, const Json& args) {
    std::string ref = args.has("ref") ? args["ref"].as_str() : "";
    if (ref.empty()) return "错误：ref 不能为空";
    int64_t id = resolve_ref(db, ref);
    if (!id) return "未找到项目：" + ref;
    auto r = db.query_params("SELECT * FROM project WHERE id=?", {std::to_string(id)});
    if (!r.size()) return "未找到项目：" + ref;

    std::string s;
    auto line = [&](const char* k, const std::string& v) {
        if (!v.empty()) { s += k; s += ": "; s += v; s += "\n"; }
    };
    line("id",       r.get(0, "id"));
    line("name",     r.get(0, "name"));
    line("path",     r.get(0, "path"));
    line("kind",     r.get(0, "kind"));
    line("status",   r.get(0, "status"));
    line("purpose",  r.get(0, "purpose"));
    line("lang",     r.get(0, "lang"));
    line("loc",      r.get(0, "loc"));
    line("files",    r.get(0, "file_count"));
    line("git",      r.get(0, "git_remote"));
    line("how_to_run", r.get(0, "how_to_run"));
    line("key_logic",  r.get(0, "key_logic"));
    line("gotchas",    r.get(0, "gotchas"));
    line("origin",     r.get(0, "origin"));

    auto tags = db.query_params(
        "SELECT group_concat(t.name,' ') a FROM project_tag pt JOIN tag t ON t.id=pt.tag_id WHERE pt.project_id=?",
        {std::to_string(id)});
    if (tags.size()) line("tags", tags.get(0, "a"));
    auto kws = db.query_params("SELECT group_concat(term,' ') a FROM keyword WHERE project_id=?",
                               {std::to_string(id)});
    if (kws.size()) line("keywords", kws.get(0, "a"));
    auto ent = db.query_params("SELECT kind,command,target FROM entry_point WHERE project_id=?", {std::to_string(id)});
    for (size_t i = 0; i < ent.size(); ++i)
        s += "entry[" + ent.get(i, "kind") + "]: " + ent.get(i, "command") + " " + ent.get(i, "target") + "\n";
    return s;
}

static std::string tool_list(Db& db, const Json& args) {
    std::string where = " WHERE status!='deleted'";
    std::vector<std::string> vals;
    if (args.has("kind"))   { where += " AND kind=?";   vals.push_back(args["kind"].as_str()); }
    if (args.has("status")) { where = " WHERE status=?"; vals.clear(); vals.push_back(args["status"].as_str()); }
    int limit = args.has("limit") ? (int)args["limit"].as_int(100) : 100;
    auto r = db.query_params(
        "SELECT id,name,kind,lang,loc,purpose FROM project" + where + " ORDER BY id LIMIT " + std::to_string(limit),
        vals);
    std::string s;
    for (size_t i = 0; i < r.size(); ++i)
        s += "[" + std::to_string(r.get_int(i, "id")) + "] " + r.get(i, "name") + " (" + r.get(i, "kind") +
             ", " + r.get(i, "lang") + ", " + r.get(i, "loc") + " 行) — " + r.get(i, "purpose") + "\n";
    return s + "-- 共 " + std::to_string(r.size()) + " 项";
}

static std::string tool_upsert(Db& db, const Json& args) {
    std::string path = args.has("path") ? args["path"].as_str() : "";
    if (path.empty()) return "错误：path 不能为空";
    std::vector<std::pair<std::string, std::string>> kv;
    kv.push_back({"path", norm_path(path)});
    for (const char* k : {"name", "purpose", "kind", "status", "how_to_run", "key_logic", "gotchas"})
        if (args.has(k)) kv.push_back({k, args[k].as_str()});
    kv.push_back({"origin", "ai"});

    Db::Txn t(db);
    bool created = false; std::string err;
    int64_t id = db.upsert_project_by_path(kv, &created, &err);
    if (!id) return "写入失败：" + err;
    db.reindex_fts(id);
    if (!t.commit()) return "提交失败";
    return std::string(created ? "已新建" : "已更新") + " id=" + std::to_string(id);
}

static std::string tool_sym(Db& db, const Json& args) {
    std::string nm = args.has("name") ? args["name"].as_str() : "";
    if (nm.empty()) return "错误：name 不能为空";
    int limit = args.has("limit") ? (int)args["limit"].as_int(20) : 20;
    std::vector<std::string> vals = {nm, "%" + sql_like_escape(nm) + "%", nm, std::to_string(limit)};
    auto r = db.query_params(
        "SELECT p.name AS project, s.name, s.kind, s.file, s.line, s.container "
        "FROM symbol s JOIN project p ON p.id=s.project_id "
        "WHERE (s.name=? OR s.name LIKE ? ESCAPE '\\') "
        "ORDER BY (s.name=?) DESC, length(s.name), p.name LIMIT ?", vals);
    if (!r.size()) return "没有匹配的符号：" + nm;
    std::string out;
    for (size_t i = 0; i < r.size(); ++i) {
        std::string c = r.get(i, "container");
        out += r.get(i, "project") + "  " + (c.empty() ? "" : c + ".") + r.get(i, "name") +
               " (" + r.get(i, "kind") + ")\n    " + r.get(i, "file") + ":" +
               std::to_string(r.get_int(i, "line")) + "\n";
    }
    return out;
}

static std::string tool_remember(Db& db, const Json& args) {
    std::string text = args.has("text") ? args["text"].as_str() : "";
    if (text.empty()) return "错误：text 不能为空";
    std::string pid = "NULL";
    if (args.has("project")) {
        std::string ref = args["project"].as_str();
        int64_t id = resolve_ref(db, ref);
        if (id) pid = std::to_string(id);
        else text = "[" + ref + "] " + text;      // 项目没入库也先记成全局便签
    }
    std::string tags = args.has("tags") ? args["tags"].as_str() : "";
    if (!db.run_params("INSERT INTO note(project_id, body, tags) VALUES(" + pid + ",?,?)", {text, tags}))
        return "写入失败：" + db.last_error();
    int64_t nid = db.last_insert_id();
    db.run_params("INSERT INTO note_fts(rowid, body, tags) VALUES(?,?,?)",
                  {std::to_string(nid), bigram_index(text), bigram_index(tags)});
    return "已记住 #" + std::to_string(nid) + "：" + text.substr(0, 60);
}

static std::string tool_recall(Db& db, const Json& args) {
    std::string q = args.has("query") ? args["query"].as_str() : "";
    int limit = args.has("limit") ? (int)args["limit"].as_int(15) : 15;
    std::string out;
    if (q.empty()) {
        auto r = db.query_params(
            "SELECT n.id, coalesce(p.name,'(全局)') AS proj, n.body, n.created_at FROM note n "
            "LEFT JOIN project p ON p.id=n.project_id ORDER BY n.id DESC LIMIT ?",
            {std::to_string(limit)});
        for (size_t i = 0; i < r.size(); ++i)
            out += "#" + std::to_string(r.get_int(i, "id")) + " [" + r.get(i, "proj") + "] " +
                   r.get(i, "body") + "\n";
        return out.empty() ? "(还没有便签)" : out;
    }
    std::string mq = build_fts_query(q);
    if (mq.empty()) return "查询为空";
    auto r = db.query_params(
        "SELECT n.id, coalesce(p.name,'(全局)') AS proj, n.body FROM note_fts "
        "JOIN note n ON n.id=note_fts.rowid LEFT JOIN project p ON p.id=n.project_id "
        "WHERE note_fts MATCH ? ORDER BY n.id DESC LIMIT ?", {mq, std::to_string(limit)});
    for (size_t i = 0; i < r.size(); ++i)
        out += "#" + std::to_string(r.get_int(i, "id")) + " [" + r.get(i, "proj") + "] " +
               r.get(i, "body") + "\n";
    return out.empty() ? ("没有匹配「" + q + "」的便签") : out;
}

int cmd_mcp(Ctx& c, const Args& a) {
    (void)a;
    std::string sc = "";
    {
        // mcp 模式下也要保证 schema
        for (auto& cand : {std::string("schema/schema.sql"),
                           std::string("../schema/schema.sql")})
            if (is_file(cand)) { sc = cand; break; }
        if (!sc.empty()) c.db.apply_schema_file(sc);
    }
    log_info("mcp server on stdio (db=%s)", c.db_path.c_str());

    std::string line;
    while (std::getline(std::cin, line)) {
        if (trim(line).empty()) continue;
        std::string err;
        auto pj = Json::parse(line, &err);
        if (!pj) { log_err("bad json: %s", err.c_str()); continue; }
        const Json& req = *pj;
        std::string method = req.has("method") ? req["method"].as_str() : "";
        Json id = req.has("id") ? req["id"] : Json();

        if (method == "initialize") {
            Json result = Json::object();
            result["protocolVersion"] = "2024-11-05";
            Json caps = Json::object();
            caps["tools"] = Json::object();
            result["capabilities"] = caps;
            Json info = Json::object();
            info["name"] = "projdb";
            info["version"] = "1.0.0";
            result["serverInfo"] = info;
            write_result(id, result);
        } else if (method == "notifications/initialized" || method == "initialized") {
            // 无响应
        } else if (method == "ping") {
            write_result(id, Json::object());
        } else if (method == "tools/list") {
            Json tools = Json::array();

            auto mk = [&](const char* name, const char* desc, const char* schema_json) {
                Json t = Json::object();
                t["name"] = name;
                t["description"] = desc;
                auto sp = Json::parse(schema_json);
                t["inputSchema"] = sp ? *sp : Json::object();
                tools.push(t);
            };
            mk("find_projects", "按自然语言/关键词检索项目（中文先按 bigram 走 FTS，再 LIKE 兜底）。返回 id、名字、类别、一句话定位、路径。",
               R"({"type":"object","properties":{"query":{"type":"string","description":"检索词，如「重复截图」「寻路」「MAA」"},"limit":{"type":"integer","default":10}},"required":["query"]})");
            mk("get_project", "取一个项目的完整卡片：路径、用途、怎么跑、核心逻辑、坑、标签、关键词、入口。",
               R"({"type":"object","properties":{"ref":{"type":"string","description":"id / 名字 / 路径 / 别名"}},"required":["ref"]})");
            mk("list_projects", "列出项目（可按 kind/status 过滤）。",
               R"({"type":"object","properties":{"kind":{"type":"string"},"status":{"type":"string"},"limit":{"type":"integer","default":100}}})");
            mk("find_symbol", "按类名/函数名查代码符号，返回「项目 + 文件:行」。改代码前先用它定位实现。",
               R"({"type":"object","properties":{"name":{"type":"string","description":"类名或函数名，支持部分匹配"},"limit":{"type":"integer","default":20}},"required":["name"]})");
            mk("remember", "记一条自由文本便签（结构化了不了的线索/约定/猜测），可挂项目也可全局。",
               R"({"type":"object","properties":{"text":{"type":"string"},"project":{"type":"string","description":"项目名或路径，可省"},"tags":{"type":"string"}},"required":["text"]})");
            mk("recall", "回查便签：给 query 走全文检索，不给则列最近几条。",
               R"({"type":"object","properties":{"query":{"type":"string"},"limit":{"type":"integer","default":15}}})");
            mk("upsert_project", "新建或更新一个项目卡片（AI 写入用途/逻辑/注意事项）。",
               R"({"type":"object","properties":{"path":{"type":"string"},"name":{"type":"string"},"purpose":{"type":"string"},"kind":{"type":"string"},"status":{"type":"string"},"how_to_run":{"type":"string"},"key_logic":{"type":"string"},"gotchas":{"type":"string"}},"required":["path"]})");

            Json result = Json::object();
            result["tools"] = tools;
            write_result(id, result);
        } else if (method == "tools/call") {
            std::string name = req.has("params") && req["params"].has("name") ? req["params"]["name"].as_str() : "";
            Json args = (req.has("params") && req["params"].has("arguments")) ? req["params"]["arguments"] : Json::object();
            std::string text;
            if (name == "find_projects")      text = tool_find(c.db, args);
            else if (name == "get_project")   text = tool_get(c.db, args);
            else if (name == "list_projects") text = tool_list(c.db, args);
            else if (name == "upsert_project")text = tool_upsert(c.db, args);
            else if (name == "find_symbol")   text = tool_sym(c.db, args);
            else if (name == "remember")      text = tool_remember(c.db, args);
            else if (name == "recall")        text = tool_recall(c.db, args);
            else { write_error(id, -32602, "unknown tool: " + name); continue; }
            write_result(id, text_content(text));
        } else {
            write_error(id, -32601, "method not found: " + method);
        }
    }
    return 0;
}

} // namespace projdb
