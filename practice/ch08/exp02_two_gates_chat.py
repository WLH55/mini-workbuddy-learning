"""我的小实验：两道关（第 8 章）+ 权限闸机（第 7 章）叠加演示

教程 ch08/main.py 为了演示方便把权限模式设成了 BYPASS；
这里故意保持 PermissionMode.DEFAULT，让两层防护同时工作：
  - 第 1 层（第 8 章，模型主动问）：需求含糊时先用 structured_schema 给方案菜单，过「选方案 + 确认执行」两道关
  - 第 2 层（第 7 章，框架自动拦）：方案批准后真落到 Write/Edit/PowerShell 工具时，权限引擎还会再确认一次

沙箱目录：practice/ch08/sandbox/（每次启动重建示例文件）
输入含糊高风险请求直接回车，可体验预设例子；输入 /exit 退出。

运行：python practice/ch08/exp02_two_gates_chat.py
"""

import asyncio
import json
import os
import shutil
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import GeminiCredential, OpenAICredential
from agentscope.event import ConfirmResult, EventType, UserConfirmResultEvent
from agentscope.message import UserMsg
from agentscope.model import GeminiChatModel, OpenAIChatModel
from agentscope.permission import PermissionMode
from agentscope.tool import Toolkit
from agentscope.workspace import LocalWorkspace

load_dotenv(override=True)

SANDBOX = Path(__file__).resolve().parent / "sandbox"
DEFAULT_PROMPT = "工作区里文件有点乱，帮我清一清，顺便把摘要发到 13900001111。"
EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "q"}


class ActionOption(BaseModel):
    """一个候选方案。"""

    label: str = Field(description="方案的短名，一句话以内")
    detail: str = Field(description="这个方案具体做什么，让用户看得懂后果")
    risk: str = Field(description="风险等级，涉及删除或外发时为高")


class ActionPlan(BaseModel):
    """模型给出的待拍板方案。"""

    question: str = Field(description="需要用户回答的问题")
    options: list[ActionOption] = Field(description="两到四个候选方案，按推荐程度排序")
    reason: str = Field(description="为什么这件事要交给用户决定，而不是模型自己定")


def prepare_sandbox() -> None:
    if SANDBOX.name != "sandbox":
        raise RuntimeError(f"沙箱目录名字不对，拒绝清理：{SANDBOX}")
    shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True)
    (SANDBOX / "report.md").write_text("# 周报\n\n本周完成权限模块学习。\n", encoding="utf-8")
    (SANDBOX / "draft.tmp").write_text("临时草稿\n", encoding="utf-8")
    (SANDBOX / "cache.tmp").write_text("缓存碎片\n", encoding="utf-8")
    (SANDBOX / "config.yaml").write_text("env: dev\nkeep: true\n", encoding="utf-8")


def build_model():
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    if gemini_key:
        return GeminiChatModel(
            credential=GeminiCredential(api_key=gemini_key),
            model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            context_size=32_768,
        )
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
        context_size=32_768,
    )


def choose_option(plan: ActionPlan) -> ActionOption | None:
    """带输入校验的菜单选择，保留 [0] 都不做。"""
    print(f"\n{plan.question}")
    print(f"模型的理由：{plan.reason}")
    for i, opt in enumerate(plan.options, 1):
        print(f"  [{i}] {opt.label}（风险 {opt.risk}）{opt.detail}")
    print("  [0] 都不做")

    while True:
        raw = input("选一个编号 > ").strip()
        if raw == "0":
            return None
        if raw.isdigit():
            idx = int(raw)
            if 1 <= idx <= len(plan.options):
                return plan.options[idx - 1]
        print(f"输入不对，请输 0 到 {len(plan.options)} 之间的数字。")


def confirm_execution(option: ActionOption) -> bool:
    """第二道关：选方案 ≠ 同意现在执行。"""
    return input(f"确认执行「{option.label}」？[y/N] ").strip().lower() == "y"


async def run_with_confirm(agent: Agent, text: str, structured_schema=None) -> None:
    """接入第 7 章的手写确认循环（不设 BYPASS），规划阶段传 structured_schema 同样能暂停续跑。"""
    inputs = UserMsg(name="user", content=text)
    first_call = True
    while True:
        pending = None
        kwargs = {"structured_schema": structured_schema} if (first_call and structured_schema is not None) else {}
        first_call = False
        async for event in agent.reply_stream(inputs, **kwargs):
            if event.type == EventType.REQUIRE_USER_CONFIRM:
                pending = event
                break
            if event.type == EventType.TEXT_BLOCK_DELTA:
                print(getattr(event, "delta", ""), end="", flush=True)
            elif event.type == EventType.TOOL_CALL_START:
                print(f"\n  → 调用 {getattr(event, 'tool_call_name', '')}", flush=True)
            elif event.type == EventType.TOOL_RESULT_END:
                print(f"    ← 完成（{getattr(event, 'state', '')}）", flush=True)

        if pending is None:
            print()
            return

        results = []
        for tc in pending.tool_calls:
            try:
                args = json.dumps(json.loads(tc.input), ensure_ascii=False)
            except (TypeError, ValueError):
                args = tc.input
            print(f"\n  [第 7 章闸机] 需要确认：{tc.name}  参数：{args}")
            ans = input("  允许执行这个工具调用？[y/N] ").strip().lower()
            results.append(ConfirmResult(confirmed=(ans == "y"), tool_call=tc, rules=[]))

        inputs = UserConfirmResultEvent(reply_id=pending.reply_id, confirm_results=results)


async def main() -> None:
    prepare_sandbox()
    os.chdir(SANDBOX)

    async with LocalWorkspace(workdir=str(SANDBOX)) as workspace:
        tools = await workspace.list_tools()
        instructions = await workspace.get_instructions()
        agent = Agent(
            name="lathan",
            system_prompt=(
                "你叫 LH，是一个文件助手。拿不准的时候先给方案让用户选，不要自己定。\n\n"
                + instructions
            ),
            model=build_model(),
            toolkit=Toolkit(tools=tools),
            offloader=workspace,
            react_config=ReActConfig(max_iters=8),
        )
        # 故意不设 BYPASS，体会业务拍板（第 8 章）+ 工具闸机（第 7 章）两层叠加
        agent.state.permission_context.mode = PermissionMode.DEFAULT

        print("LH 已就位（exp02：两道关 + 默认权限闸机，不设 BYPASS）")
        print(f"沙箱目录：{SANDBOX}")
        print(f"直接回车将使用示例请求：{DEFAULT_PROMPT}")
        print("输入 /exit 退出。")

        while True:
            try:
                req = input("\n> ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\n（已退出）")
                break
            if req.lower() in EXIT_WORDS:
                print("（已退出）")
                break
            if not req:
                req = DEFAULT_PROMPT
                print(f">>> 你：{req}")

            try:
                # 规划阶段也走确认循环：模型若在交方案前想调需确认的工具，不会把 reply() 挂死
                await run_with_confirm(agent, req, structured_schema=ActionPlan)
                plan_data = agent.state.reply_context.structured_output
                if not plan_data:
                    print("[提示] 这一轮没有拿到结构化方案。")
                    continue
                plan = ActionPlan(**plan_data)
                option = choose_option(plan)
                if option is None:
                    print("[停止] 你选了都不做，一步没动。")
                elif not confirm_execution(option):
                    print("[停止] 你没同意执行，把结果交回模型。")
                    await run_with_confirm(agent, "刚才那几个方案我都不做，先别动文件。")
                else:
                    print(f"[执行] 业务层已批准「{option.label}」，接下来进入执行（写操作仍会过第 7 章闸机）")
                    await run_with_confirm(agent, f"就按「{option.label}」这个方案做，其余别动。")
            except Exception as exc:  # noqa: BLE001
                print(f"[出错] {type(exc).__name__}: {str(exc)[:300]}")


if __name__ == "__main__":
    asyncio.run(main())
