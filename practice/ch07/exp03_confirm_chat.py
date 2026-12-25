"""我的小实验：带手写确认循环的工作区聊天

对应第 7 章 7.1 ~ 7.4。工作区用本文件夹下的 sandbox/，权限默认 DEFAULT（写文件/跑命令都先问你）。
和第 5 章 exp02 只读聊天的区别：这里挂了完整工作区工具（Write/Edit/PowerShell 都有），
靠手写的确认循环把关。

命令：
  /mode default|accept_edits|explore|dont_ask   切换权限模式
  /rules                                        查看当前 allow / ask / deny 规则
  /exit                                         退出

运行：python practice/ch07/exp03_confirm_chat.py
"""

import asyncio
import json
import os
import shutil
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import GeminiCredential, OpenAICredential
from agentscope.event import ConfirmResult, EventType, UserConfirmResultEvent
from agentscope.message import UserMsg
from agentscope.model import GeminiChatModel, OpenAIChatModel
from agentscope.permission import (
    PermissionBehavior,
    PermissionMode,
    PermissionRule,
)
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

SANDBOX = Path(__file__).resolve().parent / "sandbox"
EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "q"}
MODE_MAP = {
    "default": PermissionMode.DEFAULT,
    "accept_edits": PermissionMode.ACCEPT_EDITS,
    "explore": PermissionMode.EXPLORE,
    "dont_ask": PermissionMode.DONT_ASK,
}


def prepare_sandbox() -> None:
    if SANDBOX.name != "sandbox":
        raise RuntimeError(f"沙箱目录名字不对，拒绝清理：{SANDBOX}")
    shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True)
    (SANDBOX / "notes.md").write_text("# 工作笔记\n\n- 今天测试第 7 章权限确认\n", encoding="utf-8")
    (SANDBOX / "todo.txt").write_text("1. 试一次允许写入\n2. 试一次拒绝写入\n", encoding="utf-8")


def build_model():
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    if gemini_key:
        # Gemini 3.x 走 OpenAI 兼容接口调工具会报 thought_signature 缺失，优先走原生 GeminiChatModel
        return GeminiChatModel(
            credential=GeminiCredential(api_key=gemini_key),
            model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        )
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
    )


def pretty_input(raw: str) -> str:
    try:
        return json.dumps(json.loads(raw), ensure_ascii=False)
    except (TypeError, ValueError):
        return raw


def print_rules(agent: Agent) -> None:
    ctx = agent.state.permission_context
    print(f"当前模式：{ctx.mode.value}")
    for label, bucket in (("allow", ctx.allow_rules), ("ask", ctx.ask_rules), ("deny", ctx.deny_rules)):
        if not bucket:
            print(f"  {label}_rules: （空）")
            continue
        print(f"  {label}_rules:")
        for tool_name, rules in bucket.items():
            for r in rules:
                print(f"    - {tool_name}: content={r.rule_content!r} source={r.source}")


async def chat_with_confirm(agent: Agent, question: str) -> None:
    start = time.perf_counter()
    inputs = UserMsg(name="user", content=question)
    pauses = 0

    while True:
        pending = None
        async for event in agent.reply_stream(inputs):
            kind = event.type
            if kind == EventType.REQUIRE_USER_CONFIRM:
                pending = event
                break
            if kind == EventType.TEXT_BLOCK_DELTA:
                print(getattr(event, "delta", ""), end="", flush=True)
            elif kind == EventType.TOOL_CALL_START:
                elapsed = (time.perf_counter() - start) * 1000
                print(f"\n  [{elapsed:6.0f}ms] → {getattr(event, 'tool_call_name', '')}", flush=True)
            elif kind == EventType.TOOL_RESULT_END:
                elapsed = (time.perf_counter() - start) * 1000
                print(f"  [{elapsed:6.0f}ms] ← 完成（{getattr(event, 'state', '')}）", flush=True)

        if pending is None:
            print()
            break

        pauses += 1
        results = []
        for tc in pending.tool_calls:
            print(f"\n  ⚠ 需要确认：{tc.name}")
            print(f"    参数：{pretty_input(tc.input)}")
            answer = input("    允许执行？[y] 允许 / [n] 拒绝 / [a] 始终允许 > ").strip().lower()

            rules = []
            if answer == "a":
                if tc.name == "PowerShell":
                    print("    [警告] Windows 下 PowerShell 没有 bypass_immune 保护，始终允许将放行所有命令！")
                elif tc.name == "Bash":
                    print("    [提示] Bash 的高危命令带 bypass_immune，始终允许也盖不住 rm -rf。")
                rule = PermissionRule(
                    tool_name=tc.name,
                    rule_content="",
                    behavior=PermissionBehavior.ALLOW,
                    source="user",
                )
                # 只放进 ConfirmResult.rules，框架在收到确认时会自动调 add_rule，避免重复写入
                rules.append(rule)
                print(f"    已记住：{tc.name} 今后直接放行")

            results.append(
                ConfirmResult(
                    confirmed=answer in ("y", "a"),
                    tool_call=tc,
                    rules=rules,
                ),
            )

        inputs = UserConfirmResultEvent(
            reply_id=pending.reply_id,
            confirm_results=results,
        )

    total = (time.perf_counter() - start) * 1000
    print(f"（本轮暂停确认 {pauses} 次 | 总耗时 {total:.0f}ms）")


async def main() -> None:
    prepare_sandbox()
    # 切进沙箱目录，让 ACCEPT_EDITS / DONT_ASK 正确识别「工作区内/外」
    os.chdir(SANDBOX)

    async with LocalWorkspace(workdir=str(SANDBOX)) as workspace:
        tools = await workspace.list_tools()
        instructions = await workspace.get_instructions()
        agent = Agent(
            name="lathan",
            system_prompt="你叫 LH，是一个文件管理助手。所有操作优先在当前工作区内完成，回答简短。\n\n" + instructions,
            model=build_model(),
            toolkit=Toolkit(tools=tools),
            offloader=workspace,
            react_config=ReActConfig(max_iters=8),
        )
        agent.state.permission_context.mode = PermissionMode.DEFAULT

        print(f"LH 已就位（exp03：带确认循环的工作区聊天）")
        print(f"工作区：{SANDBOX} | 当前模式：{agent.state.permission_context.mode.value}")
        print("命令：/mode <default|accept_edits|explore|dont_ask> | /rules | /exit")

        while True:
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
            if text.lower() == "/rules":
                print_rules(agent)
                continue
            if text.lower().startswith("/mode"):
                parts = text.split()
                if len(parts) == 2 and parts[1].lower() in MODE_MAP:
                    agent.state.permission_context.mode = MODE_MAP[parts[1].lower()]
                    print(f"已切换到模式：{agent.state.permission_context.mode.value}")
                else:
                    print(f"可选模式：{', '.join(MODE_MAP)}")
                continue

            try:
                await chat_with_confirm(agent, text)
            except Exception as exc:  # noqa: BLE001
                print(f"[出错] {type(exc).__name__}: {str(exc)[:300]}")


if __name__ == "__main__":
    asyncio.run(main())
