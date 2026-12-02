# data/

数据库目录。**`*.db` 不入版本库**（已在 `.gitignore` 里）。

库里的字段天然带本机事实：绝对路径、私有 git remote、内网设备地址、仓库代号。
这些不是可以公开的代码，所以只留在本机。

```bash
export PROJDB_DB=./data/projdb.db    # 默认就是这个路径，可以不用设
./build/projdb.exe init              # 建库
./build/projdb.exe scan <项目根> --apply
```

要把数据给别人看，导出脱敏副本（不进本仓库）：

```bash
python tools/sanitize_export.py --out dist/projdb.public.db
```
