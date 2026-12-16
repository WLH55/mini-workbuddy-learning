"""我的小实验：换个会"思考"的模型，事件流会变吗？

对应第 2 章 2.5 节：事件序列随模型、是否开启思考而变，别背序列，记原因。
教程示例输出里有 THINKING_BLOCK，我用 deepseek-chat 一个都没跑到，
所以这里把两个模型各跑一遍同样的提问，放在一起对照。

运行：python practice/ch02/exp02_model_event_compare.py
"""

import asyncio
import os

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel

load_dotenv(override=True)

QUESTION = "用一句话说明什么是异步编程"
# 三个对照：chat 不带思考；reasoner 理论上带思考但走 AgentScope 没吐出来（见 exp03）；
# flash 是 .env 里换的新模型，2026-12-17 实测 thinking 能出现在记忆列表里，拉进来对照
MODELS = ("deepseek-chat", "deepseek-reasoner", "deepseek-flash")


def build_model(model_name: str) -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=model_name,
    )


def describe(event) -> str:
    """挑一个最值得看的字段。"""
    for field in ("delta", "state", "finished_reason"):
        value = getattr(event, field, None)
        if value is not None:
            return f"{field}={value!r}"
    return ""


async def collect(model_name: str) -> tuple[list, list]:
    """跑一轮，返回 (事件列表, 最后那条 assistant 消息的 content)。"""
    agent = Agent(
        name="Buddy",
        system_prompt="你叫 Buddy，回答简短。",
        model=build_model(model_name),
    )
    events = []
    stream = agent.reply_stream(UserMsg(name="user", content=QUESTION))
    try:
        async for event in stream:
            events.append(event)
    finally:
        await stream.aclose()
    return events, agent.state.context[-1].content


def print_stream(events: list) -> None:
    """连续同类型的事件压成一行，方便看结构。"""
    i = 0
    while i < len(events):
        j = i
        while j + 1 < len(events) and events[j + 1].type == events[i].type:
            j += 1
        count = j - i + 1
        head = f"[{i:02d}]" if count == 1 else f"[{i:02d}..{j:02d}]"
        first = describe(events[i])
        if count > 1:
            sample = " ".join(repr(e.delta) for e in events[i : min(i + 4, j + 1)])
            first = f"{count} 个 delta，例如 {sample}"
        print(f"  {head:<12} {events[i].type.value:<22} {first}")
        i = j + 1


async def main() -> None:
    for model_name in MODELS:
        print("=" * 70)
        print(f"模型：{model_name}")
        print("=" * 70)
        try:
            events, content = await collect(model_name)
        except Exception as exc:  # noqa: BLE001
            print(f"  跑失败了：{type(exc).__name__}: {exc}\n")
            continue

        print(f"共 {len(events)} 个事件")
        print_stream(events)

        print("  最后存进历史的那条消息，content 里的块：")
        for k, block in enumerate(content):
            print(f"    [{k}] {block.type}")

        if model_name == MODELS[0]:
            print("  前 4 个事件原样打印（看看事件上到底挂了什么）：")
            for event in events[:4]:
                print("   ", repr(event))
        print()


if __name__ == "__main__":
    asyncio.run(main())
