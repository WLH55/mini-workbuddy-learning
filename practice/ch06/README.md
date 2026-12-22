# 第 6 章的实验脚本

教程脚本在官方仓库 `tutorial/code/ch06/`，我自己的实验脚本在本文件夹。都在仓库根目录运行。

| 文件 | 是什么 | 怎么跑 | 要 key |
|---|---|---|---|
| `exp01_pitfalls.py` | 把自定义工具的坑一个个踩一遍（教程四个 + 我自己踩出的第五个：behavior 传字符串） | `python practice/ch06/exp01_pitfalls.py` | 不要 |
| `exp02_build_tools_chat.py` | 挂上自己造的两个工具聊天（while 循环）；故意传非法折扣，看模型收到报错后会不会改对重调 | `python practice/ch06/exp02_build_tools_chat.py` | 要 |

教程自带的脚本（在 `tutorial/code/ch06/` 下运行）：

- `schema_demo.py`、`tool_demo.py`：不联网不要 key。看 Pydantic 参数怎么变成说明书、工具怎么脱离模型单独跑
- `main.py`：两个工具挂到 Agent 上跑一遍，末尾回放这一轮的工具调用轨迹

对应笔记：[notes/ch06-工具不够用就自己造.md](../../notes/ch06-工具不够用就自己造.md)
