"""我的小实验：读回来到底要不要清 reply_context？（正反对照）

对应第 9 章 9.3。全程用假模型，不联网，不需要 API key。

两段实验：
  A. 新开一轮对话：往 reply_context 塞入残留 cur_iter=3 和 structured_schema 后落盘读回，
     再新开一轮 agent.reply(UserMsg(...))，看框架是不是自己重建了 reply_context。
  B. 带 structured_schema 的一轮在工具确认处暂停 → 落盘 → 重建 Agent 续跑：
     - 对照组 1（正确）：load() 原样读回，reply_context 不清
     - 对照组 2（踩坑）：手贱把 reply_context.structured_schema 清成 None 再续跑
     对比两组最终拿到的工具列表和 structured_output。

运行：python practice/ch09/exp02_reply_context_trap.py
"""

import asyncio
import json
import shutil
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from pydantic import BaseModel, Field

from agentscope.agent import Agent
from agentscope.event import ConfirmResult, EventType, UserConfirmResultEvent
from agentscope.formatter import OpenAIChatFormatter
from agentscope.message import TextBlock, ToolCallBlock, UserMsg
from agentscope.model import ChatModelBase, ChatResponse, ChatUsage, FinishedReason
from agentscope.permission import PermissionMode
from agentscope.state import AgentState
from agentscope.tool import FunctionTool, Toolkit

from store import JsonStateStore

USER_ID = "lathan"
AGENT_ID = "lh"
STORE_ROOT = HERE / ".sessions" / "_exp02"


def title(text: str) -> None:
    print()
    print("=" * 72)
    print(text)
    print("=" * 72)


class SummaryPlan(BaseModel):
    """暂停续跑后希望交出的结构化结果。"""

    action: str = Field(description="接下来要做什么")
    note: str = Field(description="说明")


class ScriptedModel(ChatModelBase):
    def __init__(self, handler) -> None:
        self.model = "scripted"
        self.stream = False
        self.context_size = 32_000
        self.parameters = None
        self.max_retries = 0
        self.retry_delay = 0.0
        self.credential = None
        self.formatter = OpenAIChatFormatter()
        self.handler = handler
        self.agent: Agent | None = None
        self.seen: list[dict[str, Any]] = []

    async def __call__(self, messages: list, tools: list[dict] | None = None, tool_choice: Any = None, **kwargs: Any):
        names = [t.get("function", {}).get("name") for t in (tools or [])]
        cur_iter = self.agent.state.cur_iter if self.agent is not None else -1
        self.seen.append({"tools": names, "cur_iter": cur_iter, "tool_choice": tool_choice})
        return self.handler(len(self.seen), names, cur_iter, messages)


def make_toolkit(log: list[str]) -> Toolkit:
    def prepare_cleanup(target: str) -> str:
        """执行一次需要确认的清理预检。"""
        log.append(target)
        return f"已检查 {target}，发现 2 个临时文件"

    return Toolkit(tools=[FunctionTool(prepare_cleanup, is_read_only=False)])


async def part_a_new_turn(store: JsonStateStore) -> None:
    title("实验 A：新开一轮时，残留的 reply_context 会不会干扰？")
    s = AgentState()
    s.reply_context.structured_schema = {"type": "object", "properties": {"old": {"type": "string"}}}
    s.reply_context.cur_iter = 3
    s.tool_context.activated_groups = ["reporting"]
    store.save(USER_ID, AGENT_ID, s)
    print(
        f"  存盘前：cur_iter={s.reply_context.cur_iter}  "
        f"structured_schema有值={s.reply_context.structured_schema is not None}  "
        f"activated_groups={s.tool_context.activated_groups}"
    )

    loaded = store.load(USER_ID, AGENT_ID, s.session_id)
    assert loaded is not None
    print(
        f"  读回后：cur_iter={loaded.reply_context.cur_iter}  "
        f"structured_schema有值={loaded.reply_context.structured_schema is not None}  "
        f"activated_groups={loaded.tool_context.activated_groups}"
    )

    def handler(step, names, cur_iter, messages):
        return ChatResponse(
            content=[TextBlock(type="text", text="收到。")],
            is_last=True,
            id="r1",
            type="chat_response",
            usage=ChatUsage(input_tokens=30, output_tokens=2, time=0.01),
            finished_reason=FinishedReason.COMPLETED,
        )

    model = ScriptedModel(handler)
    agent = Agent(name="Buddy", system_prompt="测试", model=model, state=loaded)
    model.agent = agent
    await agent.reply(UserMsg(name="user", content="今天星期几？"))
    first = model.seen[0]
    print(
        f"  新开一轮首次调模型时：cur_iter={first['cur_iter']}  "
        f"带 GenerateStructuredOutput={'是' if 'GenerateStructuredOutput' in first['tools'] else '否'}"
    )
    print("  → load() 不用动 reply_context，新开一轮时框架自己会重建。")


async def run_pause_then_resume(store: JsonStateStore, clear_schema: bool, label: str) -> None:
    log: list[str] = []

    # 1. 第一个 Agent：带 structured_schema 启动，在工具确认处暂停
    def first_handler(step, names, cur_iter, messages):
        return ChatResponse(
            content=[
                ToolCallBlock(
                    type="tool_call",
                    id="c1",
                    name="prepare_cleanup",
                    input=json.dumps({"target": "sandbox"}, ensure_ascii=False),
                ),
            ],
            is_last=True,
            id="r1",
            type="chat_response",
            usage=ChatUsage(input_tokens=40, output_tokens=10, time=0.01),
        )

    m1 = ScriptedModel(first_handler)
    a1 = Agent(name="Buddy", system_prompt="测试", model=m1, toolkit=make_toolkit(log))
    m1.agent = a1
    a1.state.permission_context.mode = PermissionMode.DEFAULT

    pending = None
    stream = a1.reply_stream(UserMsg(name="user", content="先检查并给我方案"), structured_schema=SummaryPlan)
    try:
        async for event in stream:
            if event.type == EventType.REQUIRE_USER_CONFIRM:
                pending = event
                break
    finally:
        await stream.aclose()

    assert pending is not None, "预期应该在 prepare_cleanup 处暂停"
    store.save(USER_ID, AGENT_ID, a1.state)
    sid = a1.state.session_id
    saved_schema = a1.state.reply_context.structured_schema is not None
    del a1

    # 2. 模拟进程重启：从磁盘 load，可选「手贱清掉 structured_schema」
    loaded = store.load(USER_ID, AGENT_ID, sid)
    assert loaded is not None
    if clear_schema:
        loaded.reply_context.structured_schema = None

    def resume_handler(step, names, cur_iter, messages):
        if "GenerateStructuredOutput" in names:
            data = {"action": "清理 2 个临时文件", "note": "检查完成"}
            return ChatResponse(
                content=[
                    ToolCallBlock(
                        type="tool_call",
                        id="c2",
                        name="GenerateStructuredOutput",
                        input=json.dumps(data, ensure_ascii=False),
                    ),
                ],
                is_last=True,
                id="r2",
                type="chat_response",
                usage=ChatUsage(input_tokens=50, output_tokens=15, time=0.01),
            )
        return ChatResponse(
            content=[TextBlock(type="text", text="（没看到结构化工具，只好回纯文本）")],
            is_last=True,
            id="r2",
            type="chat_response",
            usage=ChatUsage(input_tokens=50, output_tokens=10, time=0.01),
            finished_reason=FinishedReason.COMPLETED,
        )

    m2 = ScriptedModel(resume_handler)
    a2 = Agent(name="Buddy", system_prompt="测试", model=m2, toolkit=make_toolkit(log), state=loaded)
    m2.agent = a2

    confirm_evt = UserConfirmResultEvent(
        reply_id=pending.reply_id,
        confirm_results=[ConfirmResult(confirmed=True, tool_call=pending.tool_calls[0], rules=[])],
    )

    final_reason = ""
    async for event in a2.reply_stream(confirm_evt):
        if event.type == EventType.REPLY_END:
            final_reason = str(getattr(event, "finished_reason", ""))

    seen_tools = m2.seen[0]["tools"] if m2.seen else []
    struct_out = a2.state.reply_context.structured_output
    last_msg = a2.state.context[-1] if a2.state.context else None
    text_out = last_msg.get_text_content() if last_msg is not None else ""
    print(f"\n  [{label}]")
    print(f"    暂停落盘时 structured_schema 有值={saved_schema} | 续跑前清空={clear_schema}")
    print(f"    工具实际执行：{log} | finished_reason={final_reason}")
    print(f"    续跑时模型看到的 tools：{seen_tools}")
    print(f"    最终 reply_context.structured_output：{struct_out}")
    print(f"    最终 context[-1].get_text_content()：{text_out!r}")


async def part_b_pause_resume(store: JsonStateStore) -> None:
    title("实验 B：带 structured_schema 暂停确认 → 落盘 → 重建 Agent 续跑")
    await run_pause_then_resume(store, clear_schema=False, label="对照组 1：原样读回（正确）")
    await run_pause_then_resume(store, clear_schema=True, label="对照组 2：手贱清掉 structured_schema")


async def main() -> None:
    shutil.rmtree(STORE_ROOT, ignore_errors=True)
    store = JsonStateStore(str(STORE_ROOT))
    try:
        await part_a_new_turn(store)
        await part_b_pause_resume(store)
    finally:
        shutil.rmtree(STORE_ROOT, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
