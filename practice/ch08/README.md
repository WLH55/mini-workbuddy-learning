# 第 8 章的实验脚本

教程脚本在官方仓库 `tutorial/code/ch08/`，我自己的实验脚本在本文件夹。都在仓库根目录运行。

| 文件 | 是什么 | 怎么跑 | 要 key |
|---|---|---|---|
| `exp01_structured_mechanics.py` | 离线验证 `structured_schema` 内部机制：不提前收走原有工具、校验失败退回重填、`get_text_content()` 固定英文占位与原文去向、撞 `max_iters` 宽限轮锁死 `tool_choice`、两道关模拟 | `python practice/ch08/exp01_structured_mechanics.py` | 不要 |
| `exp02_two_gates_chat.py` | 两道关 + 第 7 章确认循环叠加演示：不设 `BYPASS`，业务拍板和权限闸机各管各的；带输入校验和 `[0] 都不做` | `python practice/ch08/exp02_two_gates_chat.py` | 要 |

沙箱目录是本文件夹下的 `sandbox/`，脚本每次运行会重建里面的示例文件；它已列入 `.gitignore`，不会进仓库。

教程自带的脚本（在 `tutorial/code/ch08/` 下运行）：

- `probe_ask.py`：用假模型跑通两道关（不要 key）
- `main.py`：挂工作区工具 + `structured_schema` 走完整流程（注意教程 demo 里留了 `BYPASS`）

对应笔记：[notes/ch08-别乱猜先问一句.md](../../notes/ch08-别乱猜先问一句.md)
