"""我的小实验：跟一个有工具的 Agent 聊天，看它每轮怎么"伸手"

对应第 3 章（工具）和第 4 章（ReAct 循环）。每聊一句，打印两样东西：
  · 时间线：这一轮调了几次模型、要了哪些工具、每一拍停在哪（看"循环转了几圈"）
  · 纸条：它递出的工具调用（名字 + 参数）和框架回填的结果（看"一次工具调用长什么样"）

命令：
  /tools   看模型眼里的工具说明书
  /memory  看整个记忆列表
  /exit    退出（Ctrl+C 也行）

可以试试：
  现在几点？顺便数一下这句话有多少字：今天天气不错    ← 一轮里同时要两个工具
  掷骰子，掷出 6 点才停，告诉我掷了几次                 ← 要转好几圈，圈数每次都不一样
  帮我读一下 secret.txt 里写了什么                      ← 工具会报错，看它怎么办
  你好                                                  ← 用不着工具，直接回

这里挂的都是"查一查、算一算"的工具，碰不到文件，所以放心随便聊。

运行：python practice/ch03/exp02_tool_chat.py
"""

import asyncio
import json
import os
import random
import time
from datetime import datetime

from dotenv import load_dotenv

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.tool import FunctionTool, Toolkit

load_dotenv(override=True)

EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "q"}
SYSTEM_PROMPT = "你叫 LH，回答简短。需要用工具获取信息时必须调用工具，不要凭记忆猜测。"

# 事件名 -> 缩进层级。只列要上时间线的事件，其余（逐字增量、开始/结束的过渡事件）不显示
DEPTH = {
    "REPLY_START": 0,
    "REPLY_END": 0,
    "EXCEED_MAX_ITERS": 0,  # 转满 max_iters 时框架会发这一个
    "MODEL_CALL_START": 1,
    "MODEL_CALL_END": 1,
    "TOOL_CALL_START": 2,
    "TOOL_RESULT_END": 2,
}

FINISH_NOTE = {
    "exceed_max_iters": "转满 max_iters 被拦下来了（第 4 章 4.5 讲这事）",
    "interrupted": "被打断了",
    "error": "中间出错了",
}


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
    )


# ---------------------------------------------------------------------------
# 四个工具：普通函数 + 类型注解 + docstring（docstring 是写给模型看的说明书）
# ---------------------------------------------------------------------------
def get_current_time() -> str:
    """获取当前的日期和时间。

    当用户询问"现在几点""今天几号""星期几"这类问题时使用本工具。
    你无法感知真实时间，遇到时间问题必须调用本工具，不要凭记忆回答。
    """
    now = datetime.now()
    week = "一二三四五六日"[now.weekday()]
    return now.strftime("%Y-%m-%d %H:%M:%S") + f"，星期{week}"


def count_text(text: str) -> str:
    """统计一段文本的字符数、中文字数与行数。

    当用户让你数字数、统计字符时使用本工具。不要自己数，必须调用本工具。

    Args:
        text: 需要统计的文本内容。
    """
    chinese = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    lines = text.count("\n") + 1
    return f"总字符数 {len(text)}，其中中文 {chinese} 个字，共 {lines} 行。"


def roll_dice(sides: int = 6) -> str:
    """掷一个骰子，返回点数。

    用户想掷骰子、抽随机数、碰运气时使用本工具。结果是完全随机的，你无法预测，必须调用本工具。

    Args:
        sides: 骰子有几面，默认 6。
    """
    return f"掷出了 {random.randint(1, sides)} 点"


def read_secret() -> str:
    """读取受保护文件 secret.txt 的内容。

    当用户想看 secret.txt 里写了什么时使用本工具。
    """
    raise PermissionError("secret.txt 受保护，没有读取权限")


def build_toolkit() -> Toolkit:
    # is_read_only=True：告诉框架"这些工具只查不改"，默认权限模式下直接放行
    return Toolkit(
        tools=[
            FunctionTool(get_current_time, is_read_only=True),
            FunctionTool(count_text, is_read_only=True),
            FunctionTool(roll_dice, is_read_only=True),
            FunctionTool(read_secret, is_read_only=True),
        ],
    )


def short(value: object, width: int = 60) -> str:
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
    """取出工具结果的文字。教程里手拼的消息，output 是字符串；真实跑出来的是一串 TextBlock。"""
    output = block.output
    if isinstance(output, str):
        return output
    return "".join(getattr(item, "text", "") for item in output)


def explain_round(blocks: list) -> str:
    """一句话说清这一轮的结构：模型一口气要了几个工具，框架是不是等结果凑齐才再问模型。"""
    calls = sum(1 for b in blocks if b.type == "tool_call")
    if calls == 0:
        return "这轮没要工具，模型直接回答了。"
    results = sum(1 for b in blocks if b.type == "tool_result")
    first_result = next(i for i, b in enumerate(blocks) if b.type == "tool_result")
    first_batch = sum(1 for b in blocks[:first_result] if b.type == "tool_call")
    if first_batch == calls:
        return (
            f"模型一口气要了 {calls} 个工具（一次说完的），"
            f"框架等 {results} 个结果都回来，才带着它们再问了一次模型。"
        )
    return (
        f"模型分几次要的工具：先要 {first_batch} 个，看到结果后又接着要，一共 {calls} 个。"
        f"每次都是结果凑齐了，才再问一次模型。"
    )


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

            if kind not in DEPTH:
                continue
            elapsed = (time.perf_counter() - start) * 1000
            print(f"{elapsed:8.0f}ms  {'  ' * DEPTH[kind]}{kind:<20} {payload(event)}")
    finally:
        await stream.aclose()

    last = agent.state.context[-1]
    print("这一轮存进记忆的纸条：")
    call_index = {}  # 工具调用的编号 -> 它在列表里的位置。结果靠这个编号找回自己回答的是哪次调用
    for i, block in enumerate(last.content):
        kind = block.type
        if kind == "tool_call":
            call_index[block.id] = i
            print(f"  [{i}] 它递出：调 {block.name}，参数 {pretty_args(block.input)}")
        elif kind == "tool_result":
            where = call_index.get(block.id)
            back = f"（回答的是 [{where}]）" if where is not None else ""
            print(f"  [{i}] 框架回填{back}：{short(result_text(block))!r}（{block.state}）")
        elif kind == "text":
            print(f"  [{i}] 它说：{short(block.text, 40)!r}")
        else:
            print(f"  [{i}] {kind}")
    print(f"读法：{explain_round(last.content)}")

    total = (time.perf_counter() - start) * 1000
    print(
        f"汇总：模型调用 {stats['model']} 次 | 工具调用 {stats['tool']} 次"
        f" | token in={stats['in']} out={stats['out']} | 耗时 {total:.0f}ms",
    )
    if reason and reason != "completed":
        print(f"注意：这轮没正常结束，finished_reason={reason}。{FINISH_NOTE.get(reason, '')}")
    print(f"LH: {last.get_text_content()}")


async def print_tools(toolkit: Toolkit) -> None:
    print("模型眼里的工具说明书：")
    for schema in await toolkit.get_tool_schemas():
        fn = schema.get("function", schema)
        params = fn.get("parameters", {}).get("properties", {})
        print(f"  · {fn.get('name')}   参数：{list(params) or '无'}")
        print(f"    {fn.get('description', '').splitlines()[0]}")


def print_memory(context: list) -> None:
    print(f"记忆列表现在 {len(context)} 条：")
    for i, msg in enumerate(context):
        kinds = []
        for block in msg.content:
            if block.type in ("tool_call", "tool_result"):
                kinds.append(f"{block.type}({block.name})")
            else:
                kinds.append(block.type)
        print(f"  [{i}] role={msg.role:<9} name={msg.name!r:<9} [{', '.join(kinds)}]")


async def main() -> None:
    toolkit = build_toolkit()
    agent = Agent(
        name="lathan",
        system_prompt=SYSTEM_PROMPT,
        model=build_model(),
        toolkit=toolkit,
        react_config=ReActConfig(max_iters=2),  # 最多转 2 圈就停，这是个成本开关（默认 50）
    )
    print("LH 已就位（exp02：带着工具聊天。/tools 看工具，/memory 看记忆，/exit 退出）")
    print("试试：现在几点？顺便数一下这句话有多少字：今天天气不错")
    print("      掷骰子，掷出 6 点才停，告诉我掷了几次")
    print("      帮我读一下 secret.txt 里写了什么")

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
