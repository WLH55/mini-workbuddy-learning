"""我的小实验：「先读后写」这条规矩，救回了什么

对应第 5 章 5.4。工作区里放一份有好几项配置的 config.yaml，让 Agent
「把数据库地址改成 10.0.0.5，别的不要动」。然后看它这一轮的工具调用轨迹：
是直接整个覆盖（会被「先读后写」拦下来），还是先读再改。
最后把 config.yaml 打出来，数一数其余的配置还在不在。

权限这里没用教程的 BYPASS，用的是 ACCEPT_EDITS，并且一启动就把当前目录切到 sandbox/ 里：
  · 沙箱里的写：直接放行
  · 沙箱外的写：停下来等人确认（本脚本没有确认界面，所以等于做不成）
只挂 Read / Glob / Write / Edit，不挂 shell。

运行：python practice/ch05/exp04_read_before_write.py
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
from agentscope.permission import PermissionMode
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

SANDBOX = Path(__file__).resolve().parent / "sandbox"
TASK = "把 config.yaml 里的数据库地址改成 10.0.0.5，别的不要动。"
BASE_PROMPT = "你叫 LH，是一个文件管理助手，回答简短。"

CONFIG = """database:
  host: 192.168.1.10
  port: 5432
  name: demo
server:
  port: 8080
  workers: 4
log:
  level: info
  file: logs/app.log
cache:
  enabled: true
  ttl: 300
"""

# 模型要是没看过原文就整个覆盖，文件会变成这样
NAIVE = "database:\n  host: 10.0.0.5\n"

DEPTH = {
    "REPLY_START": 0,
    "REPLY_END": 0,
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


def prepare_files() -> None:
    """工作区是持久的，先清掉上次留下的，重新放一份配置。"""
    if SANDBOX.name != "sandbox":  # 只允许清这个固定名字的目录
        raise RuntimeError(f"沙箱目录名字不对，拒绝清理：{SANDBOX}")
    shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True)
    (SANDBOX / "config.yaml").write_text(CONFIG, encoding="utf-8")


def settings(text: str) -> list:
    """把配置里的每一项（有缩进的那些行）列出来。"""
    return [line.strip() for line in text.splitlines() if line.startswith("  ")]


def short(value: object, width: int = 90) -> str:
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


async def run(agent: Agent) -> bool:
    """让 Agent 干活，打印时间线。回来报告是不是中途停下来等人确认了。"""
    start = time.perf_counter()
    stopped = False
    stream = agent.reply_stream(UserMsg(name="user", content=TASK))
    try:
        async for event in stream:
            kind = event.type.value
            if kind == "REQUIRE_USER_CONFIRM":
                print("  有工具想在沙箱外面动手，被拦下等人确认。本脚本没有确认界面，这一轮到此为止。")
                stopped = True
                break
            if kind not in DEPTH:
                continue
            extra = ""
            if kind == "TOOL_CALL_START":
                extra = getattr(event, "tool_call_name", "") or ""
            elif kind == "TOOL_RESULT_END":
                extra = str(getattr(event, "state", "") or "")
            elif kind == "REPLY_END":
                extra = str(getattr(event, "finished_reason", "") or "")
            elapsed = (time.perf_counter() - start) * 1000
            print(f"{elapsed:8.0f}ms  {'  ' * DEPTH[kind]}{kind:<20} {extra}")
    finally:
        await stream.aclose()
    return stopped


def report(agent: Agent, before: str) -> None:
    """回放这一轮的工具调用，再检查 config.yaml 的结果。"""
    print("\n" + "=" * 66)
    print("这一轮它实际做了什么（按时间顺序）")
    print("=" * 66)
    blocked = False
    for msg in agent.state.context:
        for block in msg.content:
            if block.type == "tool_call":
                print(f"  -> {block.name} {short(pretty_args(block.input), 100)}")
            elif block.type == "tool_result":
                text = result_text(block)
                print(f"  <- [{block.state}] {short(text, 120)}")
                if "has not been read" in text:
                    blocked = True

    after = (SANDBOX / "config.yaml").read_text(encoding="utf-8")
    print("\nconfig.yaml 现在是这样：")
    print(after)
    print("=" * 66)
    if blocked:
        print("「先读后写」拦下了一次盲目覆盖：它想直接写，被拒了，才回头去读原文。")
    else:
        print("这次它自己先读了原文再改，没触发「先读后写」的拦截。")

    fixed = "10.0.0.5" in after and "192.168.1.10" not in after
    print(f"数据库地址改对了吗：{'改对了' if fixed else '没改对'}")
    kept = settings(after)
    lost = [line for line in settings(before) if "192.168.1.10" not in line and line not in kept]
    print(f"其余配置：原来 {len(settings(before))} 项，现在 {len(kept)} 项。")
    if lost:
        print("  丢了这些：", lost)
    else:
        print("  一项没丢。")


async def main() -> None:
    prepare_files()
    before = (SANDBOX / "config.yaml").read_text(encoding="utf-8")
    print("config.yaml 现在是这样：")
    print(before)
    print(f"一共 {len(settings(before))} 项配置。\n")

    print("--- 对比：要是没有「先读后写」这条规矩 ---")
    print("模型没看过原文，直接写一份只有数据库地址的文件，它会变成：")
    print(NAIVE)
    print(f"{len(settings(before))} 项配置只剩 {len(settings(NAIVE))} 项，其余的全没了。\n")

    old_cwd = os.getcwd()
    os.chdir(SANDBOX)  # 权限系统认的「工作目录」是进程当前目录，所以先切进沙箱
    try:
        async with LocalWorkspace(workdir=str(SANDBOX)) as workspace:
            tools = [t for t in await workspace.list_tools() if t.name in ("Read", "Glob", "Write", "Edit")]
            instructions = await workspace.get_instructions()
            agent = Agent(
                name="lathan",
                system_prompt=BASE_PROMPT + "\n\n" + instructions,
                model=build_model(),
                toolkit=Toolkit(tools=tools),
            )
            # 不用 BYPASS：ACCEPT_EDITS 只放行工作目录内的写，目录外的会停下来问
            agent.state.permission_context.mode = PermissionMode.ACCEPT_EDITS

            print(f"挂上的工具：{[t.name for t in tools]}")
            print(f"权限模式：{agent.state.permission_context.mode.value}，工作目录：{os.getcwd()}")
            print(f"\n[你] {TASK}\n")
            await run(agent)
            report(agent, before)
    finally:
        os.chdir(old_cwd)


if __name__ == "__main__":
    asyncio.run(main())
