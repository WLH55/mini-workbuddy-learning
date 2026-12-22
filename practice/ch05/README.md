# 第 5 章的实验脚本

教程脚本在官方仓库 `tutorial/code/ch05/`，我自己的实验脚本在本文件夹。都在仓库根目录运行。

| 文件 | 是什么 | 怎么跑 | 要 key |
|---|---|---|---|
| `exp01_meet_the_workspace.py` | 不调模型，打开工作区看五件事：工具清单、环境说明、锚点、先读后写、reset 清什么 | `python practice/ch05/exp01_meet_the_workspace.py` | 不要 |
| `exp02_workspace_chat.py` | 只读聊天（while 循环）：只挂 Glob/Grep/Read，权限保持默认，随便聊也动不了文件 | `python practice/ch05/exp02_workspace_chat.py` | 要 |
| `exp03_instructions_matter.py` | 环境说明拼不拼进人设的 A/B 对比（同一个问题问两个 Agent） | `python practice/ch05/exp03_instructions_matter.py` | 要 |
| `exp04_read_before_write.py` | 让 Agent 改 config.yaml，看「先读后写」拦下多少盲目覆盖、救回多少配置 | `python practice/ch05/exp04_read_before_write.py` | 要 |

沙箱目录是本文件夹下的 `sandbox/`，脚本每次运行会重建里面的示例文件；它已列入 `.gitignore`，不会进仓库。

教程自带的脚本（在 `tutorial/code/ch05/` 下运行）：`main.py`，带 Write/Edit/PowerShell 和 `PermissionMode.BYPASS`（整体放行），照原样跑，别改成自由输入。

对应笔记：[notes/ch05-装进一个工作区.md](../../notes/ch05-装进一个工作区.md)
