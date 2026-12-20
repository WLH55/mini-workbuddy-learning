"""我的小实验：一个停不下来的循环，看 max_iters 怎么把它拦住

对应第 4 章 4.5。循环正常是"模型不再要工具"才停。这里故意做一个永远查不到结果的工具，
让模型一直调下去，再把 max_iters 压到 3，看撞上限的那一下框架做了什么。

运行：python practice/ch04/exp02_max_iters.py
"""

import asyncio
import os
import time

from dotenv import load_dotenv

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.tool import FunctionTool, Toolkit

load_dotenv(override=True)

MAX_ITERS = 3
QUESTION = "帮我盯着信号，一直查到它来为止，来了告诉我。"
SYSTEM_PROMPT = (
    "你叫 LH。用户让你等信号时，你必须反复调用 check_signal，直到它返回 OK 才能回答。"
    "不要放弃，不要凭空猜测。"
)

DEPTH = {
    "REPLY_START": 0,
    "REPLY_END": 0,
    "EXCEED_MAX_ITERS": 0,  # 撞上限时框架会发这一个
    "MODEL_CALL_START": 1,
    "MODEL_CALL_END": 1,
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


def check_signal() -> str:
    """查询后台信号是否已经到达。

    用户要求等待或确认信号时，必须反复调用本工具，直到返回 OK 才能回答用户。
    """
    return "还没有信号。请稍后再查一次。"


def short(value: object, width: int = 60) -> str:
    """太长的内容截成一行，免得刷屏。"""
    text = str(value).replace("\n", " ")
    return text if len(text) <= width else text[: width - 1] + "…"


def describe(blocks: list) -> str:
    """把一条消息的 content 压成一行：只有块的类型和名字。"""
    parts = []
    for block in blocks:
        kind = block.type
        if kind in ("tool_call", "tool_result"):
            parts.append(f"{kind}({block.name})")
        else:
            parts.append(kind)
    return "[" + ", ".join(parts) + "]"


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


async def run(agent: Agent) -> tuple[dict, str]:
    """问一句，打印时间线，回来报告统计数字和结束原因。"""
    start = time.perf_counter()
    stats = {"model": 0, "tool": 0, "in": 0, "out": 0}
    reason = ""

    stream = agent.reply_stream(UserMsg(name="user", content=QUESTION))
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
    return stats, reason


async def main() -> None:
    default = ReActConfig().max_iters
    print(f"max_iters 默认是 {default}，这里压到 {MAX_ITERS}。")
    print(f"（这个任务要是用默认值，最坏要转 {default + 1} 次模型调用才停）")
    print()

    toolkit = Toolkit(tools=[FunctionTool(check_signal, is_read_only=True)])
    agent = Agent(
        name="lathan",
        system_prompt=SYSTEM_PROMPT,
        model=build_model(),
        toolkit=toolkit,
        react_config=ReActConfig(max_iters=MAX_ITERS),
    )

    print(f"[你] {QUESTION}")
    stats, reason = await run(agent)

    last = agent.state.context[-1]
    print()
    print("撞上限之后：")
    print(f"  模型调用 {stats['model']} 次，工具调用 {stats['tool']} 次，token in={stats['in']} out={stats['out']}")
    print(f"  finished_reason = {reason}")
    print(f"  它最后说的话：{last.get_text_content()!r}")
    print(f"  记忆里最后一条消息的块：{describe(last.content)}")
    print("  记忆里框架塞过的提示（hint 块）：")
    for i, msg in enumerate(agent.state.context):
        for block in msg.content:
            if block.type == "hint":
                print(f"    第 {i} 条消息里：{short(block.hint, 150)!r}")

    print()
    if reason == "completed":
        print("模型自己先停了，没撞上限。把问题描述或人设写得更强硬一点，再跑一次。")
    else:
        print("对照第 4 章 4.5 看三件事：")
        print(f"  1. 模型调用次数是不是 {MAX_ITERS + 1}？正常是 max_iters + 1，多出来那次是框架「再催一次」的收尾")
        print("  2. finished_reason 是不是 exceed_max_iters")
        print("  3. 上面最后那条 hint，是不是框架在催模型把查到的东西总结出来")
        print()
        print("为什么会多 1：")
        print(f"  max_iters 数的是「模型可以随便要工具」的圈。{MAX_ITERS} 圈用完时，模型还没说过一句最终答复，")
        print("  历史里最后一条是工具结果。这时直接停，你什么都拿不到。所以框架再问一次，但这次不一样：")
        print("    · 塞一条提示：总结一下到目前为止的发现，用文字给最终答案，不要调工具")
        print("    · 把工具关掉（tool_choice 设成 none），它想调也调不了")
        print(f"  这次不算在 {MAX_ITERS} 圈的额度里，所以是 {MAX_ITERS} + 1。")


if __name__ == "__main__":
    asyncio.run(main())
