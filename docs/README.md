# docs/

这个目录默认**不入库**：里面的东西全是扫描/生成产物。

| 文件 | 谁生成 | 说明 |
|---|---|---|
| `projects.json` / `projects_list.json` | `tools/discover_all.py` | 发现结果 |
| `modules.json` / `modules/*.json` | `tools/build_modules.py` | L2 模块摘要 |
| `batches/*.json` | `tools/feed_batches.py` | 分批喂给外部 AI 的产出 |
| `项目全景.html` / `项目全景清单.md` | `tools/build_overview.py` | 交付给看的清单 |

它们在 `.gitignore` 里，理由和 `data/*.db` 一样：内容是本机项目清单与路径。
设计说明看 [`数据脱敏与发布.md`](数据脱敏与发布.md)。
