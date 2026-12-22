"""我的小实验：环境说明不拼进人设，模型知道多少？

对应第 5 章 5.2 的那条注：工作区生成的环境说明必须手动拼进 system_prompt，Agent 不会自己读。
两个 Agent，同一个模型、同一个工作区，唯一的区别是人设里有没有拼那段环境说明。
问它们同一个问题，看回答差多少。不挂任何工具，模型只能靠人设里告诉它的东西回答。

运行：python practice/ch05/exp03_instructions_matter.py
"""

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

SANDBOX = Path(__file__).resolve().parent / "sandbox"
BASE_PROMPT = "你叫 LH，回答简短。"
QUESTION = "我要在工作区里新建一个叫 web-scraper 的项目。按约定应该建在哪、目录怎么命名、还要建什么文件？"


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
    )


async def ask(label: str, system_prompt: str) -> None:
    agent = Agent(name="lathan", system_prompt=system_prompt, model=build_model())
    reply = await agent.reply(UserMsg(name="user", content=QUESTION))
    print(f"--- {label}")
    print(reply.get_text_content())
    print()


async def main() -> None:
    SANDBOX.mkdir(parents=True, exist_ok=True)
    async with LocalWorkspace(workdir=str(SANDBOX)) as workspace:
        instructions = await workspace.get_instructions()

        print(f"环境说明共 {len(instructions)} 字符。两个 Agent 的区别只有一个：人设里拼没拼它。")
        print(f"\n[你] {QUESTION}\n")
        await ask("Agent A：人设里没拼环境说明", BASE_PROMPT)
        await ask("Agent B：人设里拼了环境说明", BASE_PROMPT + "\n\n" + instructions)

        print("=" * 66)
        print("对照：环境说明里关于这件事的原文（英文）")
        for line in instructions.splitlines():
            if any(key in line for key in ("Create a dedicated subdirectory", "Name each project", "README.md")):
                print("  ", line.strip()[:130])


if __name__ == "__main__":
    asyncio.run(main())
