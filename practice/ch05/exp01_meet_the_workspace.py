"""我的小实验：打开一个工作区，看它到底给了什么

对应第 5 章 5.1 ~ 5.4。不调模型，不需要 key。五件事：
  一、工作区按平台给了哪些工具，哪些只读、哪些会动手
  二、它自动生成的那段环境说明长什么样
  三、「锚点」：shell 一启动站在哪；Read 只认绝对路径
  四、「先读后写」：没读过的文件不许直接覆盖
  五、退出工作区后文件还在不在；reset() 会清掉什么

工作区用的是本文件夹下的 sandbox/，每次运行都会重新放两份示例文件进去。
这里调工具是绕过权限系统直接调的（没经过 Agent），只为看清工具自己的行为。

运行：python practice/ch05/exp01_meet_the_workspace.py
"""

import asyncio
import json
import os
import shutil
from pathlib import Path

from agentscope.message import ToolCallBlock
from agentscope.state import AgentState
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

SANDBOX = Path(__file__).resolve().parent / "sandbox"

README = (
    "# 项目说明\n\n"
    "这是一个用于演示工作区的示例项目。\n"
    "它包含三个模块，采集、清洗、导出。\n"
    "目前采集模块已完成，清洗模块在开发中。\n"
)
TODO = "1. 完成清洗模块\n2. 补充单元测试\n3. 写导出文档\n"


def prepare_files() -> None:
    """工作区是持久的，先清掉上次留下的，重新放两份材料。"""
    if SANDBOX.name != "sandbox":  # 只允许清这个固定名字的目录
        raise RuntimeError(f"沙箱目录名字不对，拒绝清理：{SANDBOX}")
    shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True)
    (SANDBOX / "README.md").write_text(README, encoding="utf-8")
    (SANDBOX / "todo.txt").write_text(TODO, encoding="utf-8")


def names() -> list:
    return sorted(p.name for p in SANDBOX.iterdir())


def tree() -> str:
    lines = []
    for root, dirs, files in os.walk(SANDBOX):
        dirs.sort()
        level = len(Path(root).relative_to(SANDBOX).parts)
        lines.append("  " * level + Path(root).name + "/")
        lines += ["  " * (level + 1) + name for name in sorted(files)]
    return "\n".join(lines)


async def call(toolkit: Toolkit, agent_state: AgentState, name: str, arguments: dict) -> tuple[str, str]:
    """直接调一个工具，回来（状态, 文字）。

    全程共用同一个 agent_state：「这个文件读过了」的记录是存在 Agent 状态里的，
    每次新建一个，就等于每次都是个没读过任何文件的新会话。
    """
    call_block = ToolCallBlock(id="c", name=name, input=json.dumps(arguments, ensure_ascii=False))
    final = None
    async for chunk in toolkit.call_tool(call_block, agent_state):
        final = chunk
    status = getattr(final.state, "value", final.state)
    return str(status), "".join(getattr(b, "text", "") for b in final.content).strip()


def title(text: str) -> None:
    print()
    print("=" * 66)
    print(text)
    print("=" * 66)


async def main() -> None:
    prepare_files()
    print(f"工作区目录：{SANDBOX}")
    print("进入之前：", names())

    async with LocalWorkspace(workdir=str(SANDBOX)) as workspace:
        title("一、工作区给了哪些工具")
        tools = await workspace.list_tools()
        for t in tools:
            print(f"  {t.name:<11} 只读={t.is_read_only!s:<5} 可并发={t.is_concurrency_safe}")
        print("进入之后：", names(), "（多出来的 skills/ 是工作区自己建的）")
        toolkit = Toolkit(tools=tools)
        agent_state = AgentState()  # 全程共用，理由见 call()

        title("二、自动生成的环境说明")
        instructions = await workspace.get_instructions()
        print(f"共 {len(instructions)} 字符。开头是：")
        print("  " + instructions[:230].strip().replace("\n", "\n  ") + " …")
        print("它给模型立的规矩（原文是英文，摘前几条）：")
        rules = [line for line in instructions.splitlines() if line.startswith("- ")]
        for line in rules[:5]:
            print("   ", line[:120])

        title("三、锚点：shell 站在哪，Read 认什么路径")
        shell = "PowerShell" if any(t.name == "PowerShell" for t in tools) else "Bash"
        here = "Get-Location | Select-Object -ExpandProperty Path" if shell == "PowerShell" else "pwd"
        _, text = await call(toolkit, agent_state, shell, {"command": here})
        print(f"  {shell} 一启动所在的目录：{text}")
        leave = "Set-Location ..; (Get-Location).Path" if shell == "PowerShell" else "cd .. && pwd"
        _, text = await call(toolkit, agent_state, shell, {"command": leave})
        print(f"  在它里面往上一级：{text}")
        print("  → 起点是工作区，但一句「往上走」就出去了。它是锚点，不是笼子。")

        _, text = await call(toolkit, agent_state, "Read", {"file_path": "README.md"})
        print(f"\n  Read 传相对路径 README.md：[{text[:70]}]")
        _, text = await call(toolkit, agent_state, "Read", {"file_path": str(SANDBOX / "README.md")})
        print(f"  Read 传绝对路径：[{text.splitlines()[0].strip() if text else ''}] …")
        print("  → 锚点管的是 shell 里的相对路径。Read 压根不认相对路径。")

        title("四、先读后写")
        target = str(SANDBOX / "todo.txt")  # 脚本事先放好的，这个会话既没读过也没写过
        status, text = await call(toolkit, agent_state, "Write", {"file_path": target, "content": "改掉了"})
        print(f"  todo.txt 这个会话没见过，直接覆盖：[{status}] {text}")
        await call(toolkit, agent_state, "Read", {"file_path": target})
        status, text = await call(toolkit, agent_state, "Write", {"file_path": target, "content": "改掉了"})
        print(f"  先 Read 再覆盖：[{status}] {text[:80]}")

        mine = str(SANDBOX / "notes.txt")
        await call(toolkit, agent_state, "Write", {"file_path": mine, "content": "第一版"})
        status, text = await call(toolkit, agent_state, "Write", {"file_path": mine, "content": "第二版"})
        print(f"  自己刚新建的 notes.txt，不读直接覆盖：[{status}] {text[:60]}")
        print("  → 拦的是「这个会话没见过的已有文件」。自己写过的文件它知道内容，所以不拦。")
        print("  → 「见过没有」记在 Agent 状态里，换个新会话就得重新读。")

        title("五、退出以后文件还在吗；reset() 清掉什么")
        print("  reset 之前：")
        print(tree())
        await workspace.reset()
        print("  reset 之后：")
        print(tree())
        print("  → reset 只清工作区自己管的那几个目录（skills/、sessions/、data/），我放的文件没动。")

    print(f"\n  退出之后 is_alive = {workspace.is_alive}，文件还在：")
    print(tree())


if __name__ == "__main__":
    asyncio.run(main())
