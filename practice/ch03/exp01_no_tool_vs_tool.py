"""我的小实验：没有工具它只能编，给了工具它才会去查

对应第 3 章 3.0 / 3.1。三件事：
  一、不给工具，问它两个"它自己不可能知道"的问题，看它怎么答
  二、给它两个工具（查时间、列目录），同样的问题再问一遍
  三、把带工具那一轮存进记忆的东西打出来，看一次工具调用到底留下了什么
     （第 2 章留的疑问：reply.content 和 context[-1].content 差在哪，这里能看出来）

运行：python practice/ch03/exp01_no_tool_vs_tool.py
"""

import asyncio
import json
import os
from datetime import datetime

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.tool import FunctionTool, Toolkit

load_dotenv(override=True)

SYSTEM_PROMPT = "你叫 LH，回答简短。"  # 两个 Agent 用同一句人设，唯一的区别是有没有工具
QUESTIONS = [
    "现在几点？今天星期几？",
    "当前文件夹里有哪些文件和文件夹？",
]


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
    )


# ---------------------------------------------------------------------------
# 两个工具：都是普通函数 + 类型注解 + docstring
# ---------------------------------------------------------------------------
def get_current_time() -> str:
    """获取当前的日期和时间。

    当用户询问"现在几点""今天几号""星期几"这类问题时使用本工具。
    你无法感知真实时间，遇到时间问题必须调用本工具，不要凭记忆回答。
    """
    now = datetime.now()
    week = "一二三四五六日"[now.weekday()]
    return now.strftime("%Y-%m-%d %H:%M:%S") + f"，星期{week}"


def list_dir() -> str:
    """列出当前文件夹里的文件和文件夹名。

    当用户问"这里有哪些文件""某个文件在不在"时使用本工具。
    你看不到文件系统，必须调用本工具，不要凭空猜测文件名。
    """
    names = sorted(n for n in os.listdir(".") if not n.startswith("."))  # 点开头的隐藏文件不列
    return "\n".join(names)


def build_toolkit() -> Toolkit:
    # is_read_only=True：告诉框架"这个工具只查不改"，默认权限模式下会直接放行
    return Toolkit(
        tools=[
            FunctionTool(get_current_time, is_read_only=True),
            FunctionTool(list_dir, is_read_only=True),
        ],
    )


def short(value: object, width: int = 60) -> str:
    """太长的内容截成一行，免得刷屏。"""
    text = str(value).replace("\n", " ")
    return text if len(text) <= width else text[: width - 1] + "…"


def result_text(block) -> str:
    """取出工具结果的文字。教程里手拼的消息，output 是字符串；真实跑出来的是一串 TextBlock。"""
    output = block.output
    if isinstance(output, str):
        return output
    return "".join(getattr(item, "text", "") for item in output)


def describe(blocks: list) -> str:
    """把一条消息的 content 压成一行：只有块的类型和名字。"""
    parts = []
    for block in blocks:
        kind = block.type
        if kind == "text":
            parts.append("text")
        elif kind == "tool_call":
            parts.append(f"tool_call({block.name})")
        elif kind == "tool_result":
            parts.append(f"tool_result({block.name}, {block.state})")
        else:
            parts.append(kind)
    return "[" + ", ".join(parts) + "]"


async def main() -> None:
    print("对照用的真相（我这台电脑上的）：")
    print("  真实时间：", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("  文件夹里真的有：", ", ".join(sorted(n for n in os.listdir(".") if not n.startswith("."))))
    print()

    print("=" * 66)
    print("一、不给工具")
    print("=" * 66)
    no_tool = Agent(name="lathan", system_prompt=SYSTEM_PROMPT, model=build_model())
    for question in QUESTIONS:
        reply = await no_tool.reply(UserMsg(name="user", content=question))
        print(f"[你] {question}")
        print(f"[LH] {reply.get_text_content()}")
        print()

    print("提醒：框架每次请求都会偷偷往对话里塞一条当前时间（UTC，第 2 章的 hint 块）。")
    print("      所以它报的时间可能刚好对，也可能差 8 小时。拿上面那行真实时间对一下。")
    print()

    print("=" * 66)
    print("二、给它两个工具")
    print("=" * 66)
    toolkit = build_toolkit()
    print("模型看到的工具说明书（它没看过我的代码，只看得到这个）：")
    print(json.dumps(await toolkit.get_tool_schemas(), ensure_ascii=False, indent=2))
    print()

    with_tool = Agent(name="lathan", system_prompt=SYSTEM_PROMPT, model=build_model(), toolkit=toolkit)
    for question in QUESTIONS:
        reply = await with_tool.reply(UserMsg(name="user", content=question))
        usage = reply.usage
        cost = f"in={usage.input_tokens} out={usage.output_tokens}" if usage else "未知"

        print(f"[你] {question}")
        print(f"[LH] {reply.get_text_content()}")
        print(f"     这一轮总共花的 token：{cost}")

        # 三、这一轮存进记忆的东西
        last = with_tool.state.context[-1]
        print("     存进记忆的块：")
        for i, block in enumerate(last.content):
            kind = block.type
            if kind == "tool_call":
                print(f"       [{i}] 它递出的纸条：调 {block.name}，参数 {block.input}")
            elif kind == "tool_result":
                print(f"       [{i}] 框架回填的结果：{short(result_text(block), 50)!r}（{block.state}）")
            elif kind == "text":
                print(f"       [{i}] 它最后说的话：{short(block.text, 40)!r}")
            else:
                print(f"       [{i}] {kind}")

        print("     对比第 2 章留的疑问：")
        print(f"       reply.content        = {describe(reply.content)}")
        print(f"       context[-1].content  = {describe(last.content)}")
        print()


if __name__ == "__main__":
    asyncio.run(main())
