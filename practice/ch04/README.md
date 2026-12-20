# 第 4 章的实验脚本

教程脚本在官方仓库 `tutorial/code/ch04/`，我自己的实验脚本在本文件夹。都在仓库根目录运行。

| 文件 | 是什么 | 怎么跑 | 要 key |
|---|---|---|---|
| `exp01_break_the_loop.py` | 把循环故意写坏：三种坏掉的调用（手写 vs 框架）、历史存错看 API 怎么骂、工具炸了看模型怎么办 | `python practice/ch04/exp01_break_the_loop.py` | 第一部分不要，后两部分要 |
| `exp02_max_iters.py` | 一个停不下来的循环，`max_iters` 压到 3，看撞上限的时候框架做了什么 | `python practice/ch04/exp02_max_iters.py` | 要 |
| `exp03_concurrency.py` | 两个各等 0.5 秒的工具，`is_concurrency_safe` 一开一关，看是同时跑还是排队跑 | `python practice/ch04/exp03_concurrency.py` | 要 |
| `exp04_history_at_the_limit.py` | 不用框架，用手写循环把"转满 3 圈"走一遍，每圈结束都打印历史；再对比手写版和框架的收场方式 | `python practice/ch04/exp04_history_at_the_limit.py` | 不要（加 `--real` 换成真模型，要） |

教程自带的脚本（在 `tutorial/code/ch04/` 下运行）：

- `bare_loop.py`：不用框架，手写的 ReAct 循环
- `main.py`：同样的任务交给 `Agent`，带事件时间线。它 import 了同目录的 `bare_loop`，所以要在那个目录里跑

对应笔记：[notes/ch04-解剖ReAct循环.md](../../notes/ch04-解剖ReAct循环.md)
