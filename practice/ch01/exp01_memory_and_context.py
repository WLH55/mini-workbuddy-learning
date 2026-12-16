"""我的小实验：Agent 的"记忆"到底存在哪？模型每轮实际收到了什么？

对应第 1 章小结里那句"历史存在 Agent 对象里，所以对话有记忆"。

这是个可以自己聊天的 while 循环，边聊边看：
  · 每轮末尾的 [观察] 行：记忆列表几条了、这轮 input_tokens 是多少
    —— 故意聊得越多、问得越短，看 token 数是不是不降反升
    （因为前面所有轮次被整个重发了一遍）
  · /context：随时把记忆列表打印出来，看看里面到底存了什么
  · /raw：看看这些记忆真正发给模型前被翻译成了什么样

运行：python practice/ch01/exp01_memory_and_context.py
输入 /exit 退出（Ctrl+C / Ctrl+D 也行）。
"""

import asyncio
import os

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.formatter import OpenAIChatFormatter
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel

load_dotenv(override=True)

EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "q"}


def build_model() -> OpenAIChatModel:
    """和教程第 1 章的 build_model 一样，只是跟着 .env 走。"""
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
    )


def describe_content(content: list) -> str:
    """把一条消息的 content 压成一行：每个块的类型 + 内容开头。"""
    parts = []
    for block in content:
        if block.type == "text":
            parts.append(f"text({block.text[:24]!r})")
        elif block.type == "hint":
            parts.append("hint(框架注入的时间提示)")
        else:
            parts.append(block.type)
    return "[" + ", ".join(parts) + "]"


def print_context(context: list) -> None:
    """把记忆列表一条条打出来。"""
    print(f"记忆列表（agent.state.context）现在 {len(context)} 条：")
    for i, msg in enumerate(context):
        print(f"  [{i}] role={msg.role:<9} name={msg.name!r:<8} {describe_content(msg.content)}")


async def print_raw(context: list) -> None:
    """看看记忆真正发给模型之前被翻译成了什么样。"""
    print("实际发给模型的请求（formatter.format 之后）：")
    formatted = await OpenAIChatFormatter().format(context)
    for item in formatted:
        print("  ", item)


async def main() -> None:
    agent = Agent(
        name="lathan",
        system_prompt="你叫 LH，回答简短。",
        model=build_model(),
    )
    print("LH 已就位（exp01：边聊边看记忆怎么长。/context 看记忆，/raw 看实际请求，/exit 退出）")

    while True:  # 对话循环：读一行 -> 回一句 -> 顺便观察，直到退出
        try:
            text = input("\n> ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n（已退出）")
            break

        if not text:  # 空行不浪费调用
            continue
        if text.lower() in EXIT_WORDS:
            print("（已退出）")
            break
        if text.lower() == "/context":  # 看 Agent 内部的记忆列表
            print_context(agent.state.context)
            continue
        if text.lower() == "/raw":  # 看真正发给模型的请求
            await print_raw(agent.state.context)
            continue

        try:
            reply = await agent.reply(UserMsg(name="user", content=text))
        except Exception as exc:  # noqa: BLE001
            print(f"[出错] {type(exc).__name__}: {exc}（接着聊就行）")
            continue

        print("LH:", reply.get_text_content())
        obs = f"  [观察] 记忆列表 {len(agent.state.context)} 条"
        if reply.usage is not None:
            obs += f" | 这轮 input_tokens={reply.usage.input_tokens} output_tokens={reply.usage.output_tokens}"
        print(obs)


if __name__ == "__main__":
    asyncio.run(main())
