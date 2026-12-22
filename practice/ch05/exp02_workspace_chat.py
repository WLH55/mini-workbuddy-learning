"""我的小实验：跟一个「只能看、不能改」的工作区助手聊天

对应第 5 章 5.2。工作区给了 6 个工具，这里只挂其中 3 个只读的：Glob、Grep、Read。
不挂 Write / Edit / PowerShell，所以它动不了任何文件，随便聊。

每聊一句打印两样东西：
  · 时间线：这一轮调了几次模型、用了哪些工具
  · 纸条：它调了什么工具（参数）、框架回了什么

命令：
  /tools         看模型眼里的工具说明书
  /instructions  看拼进人设的那段环境说明
  /memory        看记忆列表
  /exit          退出

可以试试：
  工作区里有哪些文件？
  README.md 讲了什么？
  哪个文件提到了「清洗」？
  读一下这个文件：<仓库根目录>/README.md    ← 在工作区外面，看它读不读得到

运行：python practice/ch05/exp02_workspace_chat.py
"""

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

SANDBOX = Path(__file__).resolve().parent / "sandbox"
REPO_README = Path(__file__).resolve().parents[2] / "README.md"  # 工作区外面的一个文件
READ_ONLY = ("Glob", "Grep", "Read")
EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "q"}

README = (
    "# 项目说明\n\n"
    "这是一个用于演示工作区的示例项目。\n"
    "它包含三个模块，采集、清洗、导出。\n"
    "目前采集模块已完成，清洗模块在开发中。\n"
)
TODO = "1. 完成清洗模块\n2. 补充单元测试\n3. 写导出文档\n"

DEPTH = {
    "REPLY_START": 0,
    "REPLY_END": 0,
    "EXCEED_MAX_ITERS": 0,
    "MODEL_CALL_START": 1,
    "MODEL_CALL_END": 1,
    "REQUIRE_USER_CONFIRM": 1,
    "TOOL_CALL_START": 2,
    "TOOL_RESULT_END": 2,
}


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
    )


def prepare_files() -> None:
    """工作区是持久的，先清掉上次留下的，重新放两份材料。"""
    if SANDBOX.name != "sandbox":  # 只允许清这个固定名字的目录
        raise RuntimeError(f"沙箱目录名字不对，拒绝清理：{SANDBOX}")
    shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True)
    (SANDBOX / "README.md").write_text(README, encoding="utf-8")
    (SANDBOX / "todo.txt").write_text(TODO, encoding="utf-8")


def short(value: object, width: int = 70) -> str:
    """太长的内容截成一行，免得刷屏。"""
    text = str(value).replace("\n", " ")
    return text if len(text) <= width else text[: width - 1] + "…"


def pretty_args(raw: object) -> str:
    """工具参数本来就是一段 JSON，重新排一下，中文不转义。"""
    try:
        return json.dumps(json.loads(raw), ensure_ascii=False)
    except (TypeError, ValueError):
        return str(raw)


def result_text(block) -> str:
    """取出工具结果的文字。真实跑出来时 output 是一串 TextBlock。"""
    output = block.output
    if isinstance(output, str):
        return output
    return "".join(getattr(item, "text", "") for item in output)


def payload(event) -> str:
    """每个事件只挑最值得看的一个字段。"""
    kind = event.type.value
    if kind == "TOOL_CALL_START":
        return getattr(event, "tool_call_name", "") or ""
    if kind == "TOOL_RESULT_END":
        return str(getattr(event, "state", "") or "")
    if kind == "MODEL_CALL_END":
        return f"in={getattr(event, 'input_tokens', 0)} out={getattr(event, 'output_tokens', 0)}"
    if kind == "REPLY_END":
        return str(getattr(event, "finished_reason", "") or "")
    return ""


async def chat_once(agent: Agent, text: str) -> None:
    """聊一句：先打印时间线，再打印这一轮存进记忆的纸条。"""
    start = time.perf_counter()
    stats = {"model": 0, "tool": 0, "in": 0, "out": 0}
    reason = ""
    stopped = False

    print("时间线：")
    stream = agent.reply_stream(UserMsg(name="user", content=text))
    try:
        async for event in stream:
            kind = event.type.value
            if kind == "MODEL_CALL_START":
                stats["model"] += 1
            elif kind == "TOOL_CALL_START":
                stats["tool"] += 1
            elif kind == "MODEL_CALL_END":
                stats["in"] += getattr(event, "input_tokens", 0) or 0
                stats["out"] += getattr(event, "output_tokens", 0) or 0
            elif kind == "REPLY_END":
                reason = str(getattr(event, "finished_reason", "") or "")

            if kind == "REQUIRE_USER_CONFIRM":
                print("  有工具在等人确认。本脚本没有确认界面，这一轮到此为止。")
                stopped = True
                break
            if kind not in DEPTH:
                continue
            elapsed = (time.perf_counter() - start) * 1000
            print(f"{elapsed:8.0f}ms  {'  ' * DEPTH[kind]}{kind:<20} {payload(event)}")
    finally:
        await stream.aclose()

    if stopped:
        return

    last = agent.state.context[-1]
    print("这一轮存进记忆的纸条：")
    call_index = {}  # 工具调用的编号 -> 它在列表里的位置
    for i, block in enumerate(last.content):
        kind = block.type
        if kind == "tool_call":
            call_index[block.id] = i
            print(f"  [{i}] 它递出：调 {block.name}，参数 {short(pretty_args(block.input), 110)}")
        elif kind == "tool_result":
            where = call_index.get(block.id)
            back = f"（回答的是 [{where}]）" if where is not None else ""
            print(f"  [{i}] 框架回填{back}：{short(result_text(block), 90)!r}（{block.state}）")
        elif kind == "text":
            print(f"  [{i}] 它说：{short(block.text, 50)!r}")
        else:
            print(f"  [{i}] {kind}")

    total = (time.perf_counter() - start) * 1000
    print(
        f"汇总：模型调用 {stats['model']} 次 | 工具调用 {stats['tool']} 次"
        f" | token in={stats['in']} out={stats['out']} | 耗时 {total:.0f}ms",
    )
    if reason and reason != "completed":
        print(f"注意：这轮没正常结束，finished_reason={reason}")
    print(f"LH: {last.get_text_content()}")


async def print_tools(toolkit: Toolkit) -> None:
    print("模型眼里的工具说明书：")
    for schema in await toolkit.get_tool_schemas():
        fn = schema.get("function", schema)
        params = fn.get("parameters", {}).get("properties", {})
        print(f"  · {fn.get('name')}   参数：{list(params) or '无'}")
        print(f"    {fn.get('description', '').splitlines()[0]}")


def print_instructions(instructions: str) -> None:
    print(f"拼进人设的环境说明，共 {len(instructions)} 字符。开头是：")
    print("  " + instructions[:230].strip().replace("\n", "\n  ") + " …")
    print("它给模型立的规矩（摘前几条）：")
    rules = [line for line in instructions.splitlines() if line.startswith("- ")]
    for line in rules[:5]:
        print("   ", line[:120])


def print_memory(context: list) -> None:
    print(f"记忆列表现在 {len(context)} 条：")
    for i, msg in enumerate(context):
        kinds = []
        for block in msg.content:
            kinds.append(f"{block.type}({block.name})" if block.type in ("tool_call", "tool_result") else block.type)
        print(f"  [{i}] role={msg.role:<9} name={msg.name!r:<9} [{', '.join(kinds)}]")


async def main() -> None:
    prepare_files()
    async with LocalWorkspace(workdir=str(SANDBOX)) as workspace:
        tools = [t for t in await workspace.list_tools() if t.name in READ_ONLY]
        toolkit = Toolkit(tools=tools)
        instructions = await workspace.get_instructions()

        # 环境说明要手动拼进人设，Agent 不会自己去读工作区
        agent = Agent(
            name="lathan",
            system_prompt="你叫 LH，回答简短。\n\n" + instructions,
            model=build_model(),
            toolkit=toolkit,
        )
        # 没改权限模式，用的是默认的 DEFAULT：只读工具直接放行，别的会停下来问。
        # 这里只挂了只读工具，所以不会卡住。
        print(f"工作区：{SANDBOX}")
        print(f"挂上的工具（只挑了只读的）：{[t.name for t in tools]}")
        print(f"权限模式：{agent.state.permission_context.mode.value}（默认，没有整体放行）")
        print("LH 已就位（/tools 看工具，/instructions 看环境说明，/memory 看记忆，/exit 退出）")
        print("试试：工作区里有哪些文件？ / 哪个文件提到了「清洗」？")
        print(f"      读一下这个文件：{REPO_README}   ← 在工作区外面")

        while True:  # 对话循环：读一行 -> 聊一句 -> 打印这一轮的过程，直到退出
            try:
                text = input("\n> ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\n（已退出）")
                break

            if not text:
                continue
            if text.lower() in EXIT_WORDS:
                print("（已退出）")
                break
            if text.lower() == "/tools":
                await print_tools(toolkit)
                continue
            if text.lower() == "/instructions":
                print_instructions(instructions)
                continue
            if text.lower() == "/memory":
                print_memory(agent.state.context)
                continue

            try:
                await chat_once(agent, text)
            except Exception as exc:  # noqa: BLE001
                print(f"[出错] {type(exc).__name__}: {str(exc)[:300]}")
                print("      如果是在说模型不支持 tools，把 .env 里的 OPENAI_MODEL 换成 deepseek-chat 再试。")


if __name__ == "__main__":
    asyncio.run(main())
