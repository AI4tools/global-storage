# global-storage — 全局资源系统

两套互补的本地索引库，放在同一个父目录下，职责分工明确：

```
global-storage/
├─ projdb/          项目卡片库 — 回答「哪个项目在哪、干什么、怎么跑、某个类在哪一行」
└─ resource-hub/    文件资源库 — 回答「某个文件在哪、压缩包里有什么、哪些重复、怎么备份」
```

两者定位不同、不互相替代：projdb 面向**代码工程**（三层索引 + AI 接入），
resource-hub 面向**散落文件资产**（微信文件 + 压缩包 + 查重 + 备份容灾）。

## projdb（项目卡片库）

来自 [AI4tools/global-storage](https://github.com/AI4tools/global-storage)，C++20 零依赖。
L1 项目 / L2 模块 / L3 符号三层索引，中文 bigram 全文检索，原生 MCP stdio 服务。

> 当前仓库为整合后的单一 git 仓库（test 分支）。projdb 源码于 2026-12-02 从独立 clone
> 下移到本目录，原上游 `.git` 已备份至 `E:\Backups\_pre_reorg_20261202\projdb-git-backup`。
> 若需恢复与上游 `AI4tools/global-storage` 的关联，用该备份或重新 clone。

- 用法见 `projdb/README.md`，给 AI 的手册见 `projdb/AGENTS.md`
- 本机尚无编译器（g++/make），需装 MSYS2/MinGW 或下 Release 预编译包才能跑

## resource-hub（文件资源库）

Python 单文件 CLI + SQLite，当前索引 5052 个文件 / 2.4GB（微信目录）。

- 用法见 `resource-hub/README.md`
- 已做与 projdb 的兼容改造：判断字段出处、`--json`、get 命令、路径可移植、MCP 接口
- 数据库 `resource-hub/db/resource.db` 含绝对路径，**不入库**

常用：

```bash
cd resource-hub
python res.py stat
python res.py find 读写器
python res.py --json find 论文
python res.py dup
python backup.py status
python mcp.py            # 启动 MCP stdio 服务
```

## git 说明

- 唯一 git 仓库在根目录，当前分支 `test`
- `.gitignore` 排除所有 `.db`、报表、备份产物等含本机路径的敏感数据
- 提交历史：`4a2043c 整合 projdb + resource-hub：目录重组与 hub 兼容改造`
