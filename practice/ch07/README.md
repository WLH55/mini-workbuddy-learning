# 第 7 章的实验脚本

教程脚本在官方仓库 `tutorial/code/ch07/`，我自己的实验脚本在本文件夹。都在仓库根目录运行。

| 文件 | 是什么 | 怎么跑 | 要 key |
|---|---|---|---|
| `exp01_permission_matrix.py` | 离线权限实验：五种模式矩阵、Read 配 DENY 规则压过只读快通道、Windows 下 `Bash` vs `PowerShell` 的 `bypass_immune` 对比、`FunctionTool(..., permission=...)` 用法 | `python practice/ch07/exp01_permission_matrix.py` | 不要 |
| `exp02_hitl_and_pitfalls.py` | 用假模型跑通人在环暂停/续跑（允许、拒绝、始终允许、并行部分批准）以及教程 7.5 的三个坑 | `python practice/ch07/exp02_hitl_and_pitfalls.py` | 不要 |
| `exp03_confirm_chat.py` | 带手写确认循环的工作区聊天（while 循环）；支持 `/mode` 切模式、`/rules` 看规则 | `python practice/ch07/exp03_confirm_chat.py` | 要 |

沙箱目录是本文件夹下的 `sandbox/`，脚本每次运行会重建里面的示例文件；它已列入 `.gitignore`，不会进仓库。

教程自带的脚本（在 `tutorial/code/ch07/` 下运行）：

- `probe_modes.py`：不联网不要 key，打印三种默认判定、五种模式对照表和规则豁免测试
- `main.py`：挂工作区工具 + `PermissionMode.DEFAULT`，演示手写确认循环

对应笔记：[notes/ch07-别让它乱删东西.md](../../notes/ch07-别让它乱删东西.md)
