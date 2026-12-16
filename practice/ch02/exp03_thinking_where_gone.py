"""我的小实验：reasoner 的思考过程，到底丢在哪一步？

起因：exp02 里换成 deepseek-reasoner，事件流里还是一个 THINKING_BLOCK 都没有。
但直接调 DeepSeek 原生 API，同一个模型是会返回 reasoning_content（思考内容）的。
模型会想，只是走 AgentScope 这条路时没吐出来——那到底卡在哪？

思路分两步：
  一、偷看 AgentScope 实际发给 DeepSeek 的请求长什么样
  二、不经过 AgentScope，把请求里的"成分"一个一个加回去，看加到哪一步思考没了

运行：python practice/ch02/exp03_thinking_where_gone.py
"""

import asyncio
import os

from dotenv import load_dotenv
from openai import OpenAI

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel

load_dotenv(override=True)

MODEL = "deepseek-reasoner"
QUESTION = "9.11 和 9.9 哪个大？只回答那个较大的数"
SYSTEM_PROMPT = "你叫 Buddy，回答简短。"
# AgentScope 每次请求都会塞进来的一条提示（当前时间、时区）。时间随便填个固定值
HINT = (
    "<system-reminder>Treat the following as the ground truth at this "
    "point of the conversation. Anything stated earlier is outdated, and "
    "a later reminder, if any, supersedes this one:\n"
    "<current-time>2026-12-16T15:49:02</current-time>\n"
    "<timezone>UTC</timezone>\n</system-reminder>"
)


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=MODEL,
    )


class PeekedStream:
    """包在原始流外面：片段照常往下传，顺便数一数思考片段、正文片段各几个。"""

    def __init__(self, stream) -> None:
        self.stream = stream
        self.thinking = 0
        self.text = 0

    async def __aenter__(self):
        await self.stream.__aenter__()
        return self

    async def __aexit__(self, *args):
        return await self.stream.__aexit__(*args)

    def __aiter__(self):
        return self._forward()

    async def _forward(self):
        async for chunk in self.stream:
            for choice in chunk.choices:
                delta = choice.delta
                if delta is None:
                    continue
                if getattr(delta, "reasoning_content", None):
                    self.thinking += 1
                if getattr(delta, "content", None):
                    self.text += 1
            yield chunk


async def peek_agentscope_request() -> dict:
    """跑一轮 AgentScope，把它发给模型的请求参数截下来。"""
    model = build_model()
    original = model.client.chat.completions.create  # 框架内部真正发请求的地方
    box = {}

    async def create(**kwargs):
        response = await original(**kwargs)
        box["kwargs"] = kwargs
        if kwargs.get("stream"):
            response = PeekedStream(response)
            box["peeked"] = response
        return response

    model.client.chat.completions.create = create  # 换成包了一层的版本

    agent = Agent(name="Buddy", system_prompt=SYSTEM_PROMPT, model=model)
    stream = agent.reply_stream(UserMsg(name="user", content=QUESTION))
    try:
        async for _ in stream:
            pass
    finally:
        await stream.aclose()

    peeked = box.get("peeked")
    box["thinking"] = peeked.thinking if peeked else None
    box["text"] = peeked.text if peeked else None
    return box


def ask_raw(messages: list[dict]) -> tuple[int, int, object]:
    """不经过 AgentScope，直接调 DeepSeek。返回（思考片段数，正文片段数，思考 token 数）。"""
    client = OpenAI(
        api_key=os.getenv("OPENAI_API_KEY", ""),
        base_url=os.getenv("OPENAI_BASE_URL", "") or None,
    )
    stream = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        stream=True,
        stream_options={"include_usage": True},
    )
    thinking = text = 0
    reasoning_tokens = None
    for chunk in stream:
        if chunk.usage:
            details = getattr(chunk.usage, "completion_tokens_details", None)
            if details and details.reasoning_tokens is not None:
                reasoning_tokens = details.reasoning_tokens
        for choice in chunk.choices:
            delta = choice.delta
            if delta is None:
                continue
            if getattr(delta, "reasoning_content", None):
                thinking += 1
            if getattr(delta, "content", None):
                text += 1
    return thinking, text, reasoning_tokens


def as_text(text: str) -> list[dict]:
    """AgentScope 发请求时，content 是这种"块列表"的写法，不是纯字符串。"""
    return [{"type": "text", "text": text}]


# 五个请求，从最朴素的样子开始，每一步多加一个 AgentScope 请求里的成分
CASES = [
    (
        "1 裸请求，只有一句 user",
        [{"role": "user", "content": QUESTION}],
    ),
    (
        "2 加上 system 人设",
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": QUESTION},
        ],
    ),
    (
        "3 每条消息带上 name",
        [
            {"role": "system", "name": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "name": "user", "content": QUESTION},
        ],
    ),
    (
        "4 content 改成块列表的写法",
        [
            {"role": "system", "name": "system", "content": as_text(SYSTEM_PROMPT)},
            {"role": "user", "name": "user", "content": as_text(QUESTION)},
        ],
    ),
    (
        "5 末尾再加一条时间提示（AgentScope 实际发的样子）",
        [
            {"role": "system", "name": "system", "content": as_text(SYSTEM_PROMPT)},
            {"role": "user", "name": "user", "content": as_text(QUESTION)},
            {"role": "user", "content": as_text(HINT)},
        ],
    ),
]


async def main() -> None:
    print("=" * 70)
    print("一、AgentScope 实际发给 DeepSeek 的请求")
    print("=" * 70)
    try:
        box = await peek_agentscope_request()
    except Exception as exc:  # noqa: BLE001
        print(f"跑失败了：{type(exc).__name__}: {exc}")
    else:
        kwargs = box["kwargs"]
        print("参数（messages 以外）：", {k: v for k, v in kwargs.items() if k != "messages"})
        print("messages：")
        for msg in kwargs["messages"]:
            print("  ", msg)
        print(f"这一轮 DeepSeek 回了：思考片段 {box['thinking']} 个，正文片段 {box['text']} 个")
    print()

    print("=" * 70)
    print("二、不经过 AgentScope，把请求里的成分一个一个加回去")
    print("=" * 70)
    for label, messages in CASES:
        try:
            thinking, text, tokens = ask_raw(messages)
        except Exception as exc:  # noqa: BLE001
            print(f"{label}  跑失败了：{type(exc).__name__}: {exc}")
            continue
        print(f"{label}  思考片段 {thinking} | 正文片段 {text} | 思考 token {tokens}")
    print()
    print("看哪一行开始思考片段变成 0，那个成分就是嫌疑人。")
    print("建议多跑两次，确认不是巧合。再想一想：为什么这个成分会让模型不想（或者不吐）？")


if __name__ == "__main__":
    asyncio.run(main())
