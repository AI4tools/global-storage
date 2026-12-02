# 项目索引库 projdb — 给 AI 的使用手册

**先查这里，再动手。** 一个装满几千项目的磁盘，靠全盘 grep 是自杀：
几十万文件的反编译目录扫一次就能把会话拖死。库里已有 L1 项目卡片 + L2 模块 + L3 符号三层。

```
exe  <repo>/build/projdb.exe
db   <repo>/data/projdb.db          # 路径由 PROJDB_DB 决定，默认 ./data/projdb.db
```

## 30 秒上手

```bash
P=${PROJDB_EXE:-./build/projdb.exe}

$P find "武器伤害" --json      # ① 哪个项目有
$P get FPSGame --json          # ② 这个项目是什么、怎么跑、有哪些子系统
$P sym BaseGunBehavior --json  # ③ 这个类在哪个文件第几行
```

三步走完再 `Read` 具体文件。**不要一上来就 grep 全盘。**

## 决策表（照这个选命令）

| 你要回答的问题 | 命令 | 返回什么 |
|---|---|---|
| 哪个项目/模块干这件事？ | `find <词> --json` | id、name、kind、purpose、path |
| 这个项目是什么、怎么跑、有哪些子系统？ | `get <名字或路径> --json` | 卡片 + `modules[]` + `keywords[]` |
| 某个类/函数/接口在哪？ | `sym <Name> --json` | project、file、**line**、container、kind |
| 一共有哪些项目？ | `ls --json` | 全部项目（可 `--kind game` 过滤） |
| 我要写 SQL | `sql "SELECT ..." --json` | 任意查询结果 |
| 记一条线索备查 | `note add "..." --project X` | 便签，之后 `note search` 能找回 |
| 项目还没入库 | `add <path> --purpose "..."` | 新卡片（会顺带扫描） |

`<ref>` 可以是 **id / 名字 / 路径 / 别名**，都行。

## 真实输出长什么样

```bash
$P find "寻路" --json
{"count":5,"hits":[{"id":2,"kind":"game","name":"FPSGame",
  "path":"<PROJECT_ROOT>/game/FPSGame",
  "purpose":"Unity 第一人称射击游戏，含武器系统与 NavMesh 寻路","via":"fts"}, ...]}

$P sym UIManager --json
{"count":5,"symbols":[{"project":"jxgy2-ui-conform","name":"UIManager","kind":"class",
  "file":"Assets/Scripts/Framework/UIModule/UIManager/UIManager.cs","line":7,
  "container":"","path":"<PROJECT_ROOT>/gameProject/jxgy2-ui-conform"}, ...]}
```

（路径里的 `<PROJECT_ROOT>` 只是文档占位；实际库里是本机绝对路径。）

拿到 `path + file + line` 就直接 `Read(path + "/" + file)` 并跳行。

## 检索能力的边界（别指望它做的事）

| 能 | 不能 |
|---|---|
| 按功能/领域词找到项目 | 中文同义词（搜「剧情」匹配不到「对话」；要搜英文符号名或换词） |
| 定位到 类/函数 + 文件 + 行号 | 文件级说明（只有模块级摘要） |
| 项目级一句话定位、子系统清单 | 调用关系（谁调谁） |
| 中文 bigram 全文检索（2 字词可用） | 语义相似（「断线重连」要搜 `Reconnect`） |

**遇到「不能」时的正确动作**：换成英文符号名再 `sym` 一次；或 `find` 到项目后按 `path` 在**单个项目内** grep，别扫全盘。

## 什么时候不要用它

| 场景 | 直接做 |
|---|---|
| 已经知道文件路径，要看内容 | `Read`，别查库 |
| 找某字符串出现在哪 | 先 `sym` 找候选名字，再在单项目内 grep |
| 确认文件是否存在/多大 | `ls` / `stat` |
| 需要最新代码 | 库是快照，代码变了要 `scan --apply` 或 `add` 重扫 |

## AI 接入：直接跑 CLI（不用 MCP）

加 `--json` 拿结构化输出，出错写 stderr。常用：

```bash
$P find "武器伤害" --json      # 定位项目
$P get FPSGame --json          # 完整卡片
$P sym BaseGunBehavior --json  # 符号定位
$P ls --kind game --json       # 列项目
$P note search "线索" --json   # 回查便签
```

原 MCP 工具与 CLI 命令一一对应：`find_projects`→`find`、`get_project`→`get`、
`list_projects`→`ls`、`find_symbol`→`sym`、`remember`/`recall`→`note add/search`、
`upsert_project`→`add`/`set`。只需能执行 shell 即可接入。

## 维护（人会用到，AI 一般不用）

```bash
$P scan <项目根> --apply        # 重扫项目统计（默认当前目录）
$P doctor                       # 一致性检查 + 自动修 FTS
$P rebuild-fts                  # 改了 FTS 列定义后必须跑
python tools/index_symbols.py --all   # 重建符号索引
```

## 铁律

1. **不要 `grep -r` 到项目根的上一层** —— 大概率撞上几十万文件的反编译/资源目录。
2. **不要重复统计** —— `file_count` / `loc` / `lang` 库里都有。
3. **`purpose` 只是一句话**，深挖要 `get` 看 `modules`，再 `sym` 找符号。
4. 库是**快照**：代码改动后结果可能过期，`last_scan` / `last_touch` 字段能看出新旧。
5. **数据库不入库**：`data/*.db` 含本机绝对路径与私有仓库信息，只在本机存在；要对外分享用
   `python tools/sanitize_export.py` 生成脱敏副本，发布前跑 `tests/privacy_gate.sh`。
