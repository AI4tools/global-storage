# 资源库 (resource-hub)

把散在微信目录里的东西收拢成一个可查询的数据库。**扫描是只读的**：不移动、不改名、不删除任何原文件。

## 目录

```
resource-hub/
├─ config.json          根目录 + 备份配置（路径全相对，可整体搬走）
├─ res.py               资源库 CLI（扫描/检索/标签/报表）
├─ mcp.py               MCP stdio 服务（6 个工具，供 AI 直接调用）
├─ backup.py            备份服务（快照/校验/恢复/计划任务）
├─ db/resource.db       SQLite 数据库（元数据 + 全文索引 + 压缩包清单，不入库）
├─ reports/资源总览.md   自动生成的 Markdown 报表（不入库）
├─ res.cmd              Windows 包装：`res stat`
└─ backup.cmd           Windows 包装：`backup run`
```

位于 `C:\Users\11\Documents\global-storage\resource-hub\`，与 projdb 项目卡片库同属一个父目录，
职责分工见上层 `README.md`。数据库与报表含本机绝对路径，已加入 `.gitignore` 不入库。

## 现在库里有什么

- 5180 个文件 / 2.0GB，来自微信存储目录
- 978 个「收到的文件」1.6GB（硬件开发包占了大头）
- 整个 `msg\file` 里的压缩包已展开成内部条目（386、768、1663 条那种），
  所以 `find 14443`、`find JNative.jar` 这类查法是能直接命中包内文件的
- 真实可回收 ≈ 185MB 重复副本 + 360MB「压缩包与解压目录二选一」

## 常用命令

```bash
python res.py scan                  # 增量扫描（秒级）
python res.py scan --full           # 重算所有分类与哈希
python res.py stat                  # 全局统计

python res.py items -n 30           # 按"一次收发/一个包"聚合看资源条目
python res.py ls --domain hardware --min-size 40
python res.py ls --kind archive --since 2026-10
python res.py find 读写器            # 文件名/路径/备注/标签/压缩包内条目
python res.py show 4201 --entries 0  # 单条详情，含压缩包内部结构

python res.py dup                   # 跨包重复的副本（真正能回收的空间）
python res.py dup --all             # 连包内重复一起看
python res.py pairs                 # 压缩包与解压目录并存的情况
python res.py bundles               # 压缩包清单（条目数 / 解压后体积）

python res.py tag add 重要 --ids 4151,4201
python res.py tag add 待读 --query 论文
python res.py tag ls
python res.py note 4201 XK600读写器开发包:含Qt-VB-VC6-C#-Java-Android示例

python res.py stash 4151,4201 --to _test_stash   # 复制到指定目录并校验哈希

python res.py report                # 重新生成 reports/资源总览.md
python res.py root ls               # 看看纳管了哪些目录
```

`--to` 可以是相对 `resource-hub` 的目录，也可以是绝对路径。归档只复制 + 校验哈希，
重名自动加 `__<id>` 后缀，不覆盖、不移动、不删除。位置没想好就先用临时目录试，
之后换个 `--to` 重跑即可。

## 加一个新目录（Downloads / 项目盘等）

```bash
python res.py root add projects --path "D:\Projects"
python res.py scan
```

扫描是增量的：只有大小或修改时间变了的文件才会重算哈希。已删除的文件标 `present=0`，索引不丢。

## 数据库结构

| 表 | 内容 |
|---|---|
| `files` | 每个文件一行：路径、大小、时间、类型(kind)、领域(domain)、来源(source)、首尾哈希、重复组、备注 |
| `archive_entries` | 压缩包内部条目清单（zip 自动展开，GBK 名已修复） |
| `tags` / `file_tags` | 标签 |
| `search` | FTS5 全文索引（文件名 + 路径 + 备注 + 标签 + 包内条目） |
| `scans` | 每次扫描的记录，便于对比增长 |
| `roots` | 纳管的根目录 |

`kind` 是"它是什么"（image / video / doc / code / archive / build / data / thumb …），
`domain` 是"它属于哪个事"（hardware / academic / product / design / software / chat / cache …），
`source` 是"它从哪来"（msg_file / chat_media / cache / emoticon / appdata …）。

直接查库也完全可以：

```bash
sqlite3 db/resource.db "select domain, count(*), sum(size)/1048576 from files where present=1 group by 1 order by 3 desc"
```

## domain 分类规则

分类看路径+文件名里的关键词（`DOMAIN_RULES`），按优先级硬件 → 学业 → 产品 → 设计 → 软件 → 媒体 → 压缩。
新领域只要在 `res.py` 的 `DOMAIN_RULES` 里加一行关键词，然后 `python res.py scan --full`。

## 重复判定

1. 大小相同 + 首尾各 64KB 的 SHA1 相同 → 同一重复组；
2. 再看这组文件是否落在**不同**的包/收发条目里：跨包才算"可回收"（`dup_scope='cross'`），
   同一个开发包内的同名文件（如各语言 demo 都带一份 `function.dll`）标 `pkg`，不占额外空间。

保留优先级：`msg_file` > 其它来源 > 缓存；同来源里优先没有 `(1)` 后缀、路径更短的。

## 备份（backup.py）

系统文件（`resource.db` + 代码 + 配置 + 报表）定期快照到另一个盘，默认 `E:\Backups\resource-hub`。

```bash
python backup.py run          # 立刻备份一次（含 integrity_check + sha256 校验）
python backup.py status       # 快照列表 / 最近结果 / 计划任务状态
python backup.py verify       # 单独核对每份快照的 sha256
python backup.py prune        # 按保留策略清理
python backup.py restore latest          # 从最新一份**真正可用**的快照恢复
python backup.py restore 20261127-110750    # 也可以指定具体快照
python backup.py install      # 注册计划任务（每 6 小时）
python backup.py uninstall
python backup.py daemon       # 不用计划任务时的前台常驻
```

要点：

- **数据库用 SQLite backup API 导出**，不是直接拷文件，所以 WAL 还没落盘时也是一致的
- 每份快照写完立刻做 `integrity_check` + 逐文件 sha256 校验，失败会记在 `status.json` 的 `ok=false`
- 与上一份对比文件数，掉超过 20% 会打警告（防止"目录不可访问时备份出一个空库"）
- `latest/` 是最近一份的**硬链接**镜像（`fsutil hardlink list` 可验证），几乎不额外占空间
- 保留策略：近 3 天所有快照 + 每天留最新一份（30 天）+ 硬上限 40 份
- 目标盘不可用（拔了移动硬盘、盘符变了）时明确报 `盘符不可用`，不会静默失败
- 快照体积约 25MB，一份全量，没有增量链，任何一份都能单独恢复

**防坏库：**

- 写盘前先 `db_ok()` 验一遍生成的库，坏库直接中止，绝不进快照目录
- `restore` 先验快照、验过了才动正式库；恢复后立刻复验，失败自动回滚
- `restore latest` 会从新到旧逐份**实际打开验证**，跳过坏的那份自动退到上一份
- 坏快照写进 `corrupt.json`，`status` 会打 `✗损坏` 标记，不会当成好备份
- 恢复前留底（`resource.db.before-restore-*`），只保留最近 3 份

**和索引的联动：**

`backup.py run` 会先检查上次扫描时间，超过 24 小时（`--max-scan-age-hours` 可调，0 表示每次都扫）
就先跑一次 `res.py scan`，保证备份出去的库与磁盘现状一致。

**体检：**

```bash
python backup.py doctor
```

会检查：本地库是否可用、备份是否真的在**另一块物理盘**上（同盘会明确警告，因为盘坏了两份一起没）、
最新快照多久了、计划任务上次跑的结果。全部通过才返回 0。

## 整个目录丢了怎么恢复

```bash
# 1. 把备份里最新一份整个拷回原位（它自带 res.py / backup.py / config.json / reports / 库）
xcopy /s "E:\Backups\resource-hub\latest" "C:\Users\11\Documents\resource-hub\"

# 2. 库在 latest\resource.db，放回 db\ 下
move "C:\Users\11\Documents\resource-hub\resource.db" "C:\Users\11\Documents\resource-hub\db\"

# 3. 验证
python res.py stat
python res.py scan        # 让索引与磁盘重新对齐
python backup.py install  # 重新注册计划任务（换机器后必须重装）
```

`latest` 目录本身就是一个能跑的完整系统（除了计划任务要重装），已实测：把它整个搬到一个
全新目录，`res.py stat`、`res.py find`、`res.py tag ls`、`res.py report` 全部正常。

配置在 `config.json` 的 `backup` 段：`targets` 可以写多个盘，写两个就是双份异地。

## 与 projdb 的兼容（2026-12-02）

为和同目录的 projdb 项目卡片库保持一致，hub 做了四处对齐：

**1. 判断字段带出处** — `files` 表新增 `origin`(scan/human/ai)、`confidence`、`verified`。
`note`/`tag` 等人工操作会标 `origin=human, verified=1`；AI 写入默认 `origin=ai`，
且**不覆盖**已有人工字段（除非 CLI 显式 `--force`）。

```bash
python res.py note 4201 "含Qt/C#/Java示例"       # origin=human, verified=1
python res.py set 4201 --note "AI补的"            # origin=ai，人工字段不覆盖
python res.py set 4201 --note "..." --human --force # 人工强制改
python res.py ls --origin human                   # 只看人工判断过的
python res.py ls --verified                       # 只看核验过的
```

**2. CLI 对齐** — 全局 `--json` 开关，输出统一为 `{"ok":true,...}` / `{"ok":false,"error":...}`；
新增 `get <ref>`（ref 可为 id/文件名/相对路径，含压缩包内部条目），对齐 projdb 的 get。
原有 `scan/dup/pairs/backup` 等命令全部保留。

```bash
python res.py --json stat
python res.py --json find 读写器
python res.py --json get 4201
python res.py get XK600-610IC读写器开发包.zip
```

**3. 路径可移植** — 去掉硬编码 home，`db`/`reports`/备份目标全部基于脚本所在目录解析。
整个 `resource-hub` 目录（或整个 `global-storage`）拷走即可运行。

**4. MCP 接口** — `mcp.py` 提供 stdio MCP 服务，协议与 projdb 一致（JSON-RPC 2.0 / 2024-11-05）：

| 工具 | 作用 |
|---|---|
| `find_files{query,limit}` | 全文检索（含压缩包内条目） |
| `get_file{ref}` | 完整卡片 + 包内条目 |
| `list_files{kind,domain,source,origin,min_size_mb,limit}` | 条件列文件 |
| `tag_file{ref,tag,action}` | 加/删标签（标 human） |
| `note_file{ref,text}` | 写备注（AI 写入，不覆盖人工字段） |
| `stats` | 总览统计 |

接入配置：

```json
{
  "mcpServers": {
    "resource-hub": {
      "command": "python",
      "args": ["C:\\Users\\11\\Documents\\global-storage\\resource-hub\\mcp.py"]
    }
  }
}
```

> 注：本目录的中文检索仍用 `tokenize='trigram'`，2 字中文词（如「截图」「武器」）FTS 不命中，
> 由 LIKE 兜底覆盖文件名/路径/备注/包内条目。若要彻底解决，需改 bigram 并 `scan --full` 重建索引。

## 已知边界

- 微信 `.dat` 附件（聊天图片/语音）在微信内部有加密，这里只索引其外框信息，不解密。
- 微信自身 `db_storage/*.db` 是加密库，不做解析，只作为普通文件纳管（用于识别占用）。
- `msg/file` 里被解压过的目录与压缩包内容重复时，`pairs` 会列出来，但目前不会自动删。
- 归档动作只做复制 + 哈希校验，不做移动/删除。清理需要你另行确认。
