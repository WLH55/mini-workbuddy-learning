# 第 3 章的实验脚本

教程脚本在官方仓库 `tutorial/code/ch03/`，我自己的实验脚本在本文件夹。都在仓库根目录运行。

| 文件 | 是什么 | 怎么跑 | 要 key |
|---|---|---|---|
| `exp01_no_tool_vs_tool.py` | 同一个问题，不给工具和给工具各问一遍；看一次工具调用在记忆里留下了什么 | `python practice/ch03/exp01_no_tool_vs_tool.py` | 要 |
| `exp02_tool_chat.py` | 带工具的聊天（while 循环），每轮打印时间线和"纸条" | `python practice/ch03/exp02_tool_chat.py` | 要 |

这两个脚本挂的都是查时间、数字数、掷骰子这类工具，碰不到文件，随便聊不会动到电脑上的东西。

教程自带的脚本（在 `tutorial/code/ch03/` 下运行）：

- `schema_demo.py`、`list_tools.py`：看一个函数怎么变成工具说明书，不需要 key
- `main.py`：带 `Read` / `Write` / `Bash` 的完整版，会真的写文件、跑命令。问题写死在代码里，别改成自由输入

对应笔记：[notes/ch03-给它一双手.md](../../notes/ch03-给它一双手.md)
