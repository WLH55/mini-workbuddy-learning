# 第 9 章的实验脚本

教程脚本在官方仓库 `tutorial/code/ch09/`，我自己的实验脚本在本文件夹。都在仓库根目录运行。

| 文件 | 是什么 | 怎么跑 | 要 key |
|---|---|---|---|
| `store.py` | 教学版 JSON 存储层 `JsonStateStore`（三层路径 + `.meta.json`；`load()` 原样读回） | 被本目录脚本导入 | 不要 |
| `exp01_state_persistence.py` | 离线验证 `AgentState` 落盘与恢复：两个 state 隔离、磁盘文件形状与字节数、消息/任务/**权限模式与规则**/工具分组全部活下来 | `python practice/ch09/exp01_state_persistence.py` | 不要 |
| `exp02_reply_context_trap.py` | 正反对照实验：新开一轮自动重建 `reply_context`；带 `structured_schema` 暂停确认后落盘再恢复，原样读回 vs 手贱清 `structured_schema` | `python practice/ch09/exp02_reply_context_trap.py` | 不要 |
| `exp03_persistent_chat.py` | 串联第 7、8、9 章：工作区 + Task 工具 + 权限确认循环 + `JsonStateStore` 落盘（暂停和轮末都存） | `python practice/ch09/exp03_persistent_chat.py [session_id]` | 要 |

沙箱目录 `sandbox/` 和会话目录 `.sessions/` 都已列入 `.gitignore`，不会进仓库。

教程自带的脚本（在 `tutorial/code/ch09/` 下运行）：

- `probe_state.py`：不联网不要 key，演示 state 隔离、存盘、读回以及 `reply_context` 自动重建
- `store.py` + `main.py`：跨重启恢复会话和 Task 列表

对应笔记：[notes/ch09-会话要活下去.md](../../notes/ch09-会话要活下去.md)
