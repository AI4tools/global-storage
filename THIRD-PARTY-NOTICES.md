# 第三方声明 / Third-Party Notices

本仓库自身代码以 MIT 许可发布（见 [`LICENSE`](LICENSE)）。以下是随仓库分发、但版权与许可不同的组件。

## SQLite 3.54.1 amalgamation

- 文件：`vendor/sqlite3.c`、`vendor/sqlite3.h`
- 版本：3.54.1（amalgamation，编译期唯一依赖）
- 版权：SQLite 作者（D. Richard Hipp 等）
- 许可：**公有领域（public domain）**。官方声明：<https://sqlite.org/copyright.html>
- 说明：本仓库未修改 SQLite 源码，仅以 `-DSQLITE_ENABLE_FTS5`、`-DSQLITE_ENABLE_RTREE`
  等编译选项构建；中文 bigram 预处理在 `src/textproc.cpp` 里，不属于 SQLite。

## 其他

仓库内 `tasks/`、`docs/` 中提到的第三方项目名称仅用于说明设计取舍，不含其代码。
