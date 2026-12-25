"""我的小实验：人在环（HITL）暂停/续跑全流程 + 教程 7.5 三个坑

全程用假模型，不联网，不需要 API key。

第一部分：四种 HITL 场景（挂一个非只读工具 delete_note）
  A. 用户允许（y）→ 工具执行 → 同一轮继续完成回复
  B. 用户拒绝（n）→ 工具不执行，拒绝结果回到上下文，模型换方案回复，流程不崩
  C. 用户选「始终允许」（a）→ 写入 ALLOW 规则，下次同一工具不再触发确认
  D. 一轮并行发起两个工具调用：一个允许、一个拒绝，ConfirmResult 按 tool_call id 配对

第二部分：把教程 7.5 的三个坑故意踩一遍，看框架真实报错/行为
  坑 1：context.allow_rules.append(rule)
  坑 2：UserConfirmResultEvent 忘了传 reply_id
  坑 3：收到 REQUIRE_USER_CONFIRM 后重发 UserMsg，而不是 UserConfirmResultEvent

运行：python practice/ch07/exp02_hitl_and_pitfalls.py
"""

import asyncio
import json
import sys
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from pydantic import ValidationError

from agentscope.agent import Agent
from agentscope.event import ConfirmResult, EventType, UserConfirmResultEvent
from agentscope.formatter import OpenAIChatFormatter
from agentscope.message import TextBlock, ToolCallBlock, UserMsg
from agentscope.model import ChatModelBase, ChatResponse, ChatUsage, FinishedReason
from agentscope.permission import (
    PermissionBehavior,
    PermissionContext,
    PermissionEngine,
    PermissionMode,
    PermissionRule,
)
from agentscope.tool import FunctionTool, Toolkit


def title(text: str) -> None:
    print()
    print("=" * 72)
    print(text)
    print("=" * 72)


class ScriptedToolModel(ChatModelBase):
    """按剧本发工具调用、看到 tool_result 后做收尾总结的假模型。"""

    def __init__(self, calls_per_turn: list[list[tuple[str, str, dict[str, Any]]]]) -> None:
        self.model = "scripted"
        self.stream = False
        self.context_size = 32_000
        self.parameters = None
        self.max_retries = 0
        self.retry_delay = 0.0
        self.credential = None
        self.formatter = OpenAIChatFormatter()
        self._script = list(calls_per_turn)
        self.model_calls = 0

    async def __call__(self, messages: list, tools: list[dict] | None = None, tool_choice: Any = None, **kwargs: Any):
        self.model_calls += 1
        # 如果这一轮最近一条消息里已经带了 tool_result，就收尾回答
        last = messages[-1] if messages else None
        last_role = getattr(last, "role", None) if last else None
        has_result = False
        summaries = []
        if last_role == "user" and hasattr(last, "content") and isinstance(last.content, list):
            for b in last.content:
                if getattr(b, "type", None) == "tool_result":
                    has_result = True
                    out = b.output if isinstance(b.output, str) else "".join(getattr(x, "text", "") for x in b.output)
                    summaries.append(f"{b.id}=[{b.state}] {out}")
        # AgentScope 2.x 在 OpenAI formatter 之前可能还是 Msg 对象列表，兼容检查 tool_result
        for m in reversed(messages):
            if getattr(m, "role", "") == "tool":
                has_result = True
                summaries.append(f"{getattr(m, 'tool_call_id', '?')}={str(getattr(m, 'content', ''))[:60]}")
            elif getattr(m, "role", "") == "user" and not summaries:
                break

        if has_result:
            return ChatResponse(
                content=[TextBlock(type="text", text=f"收到结果（{'；'.join(summaries)}），这轮结束。")],
                is_last=True,
                id=f"r{self.model_calls}",
                type="chat_response",
                usage=ChatUsage(input_tokens=50, output_tokens=10, time=0.01),
                finished_reason=FinishedReason.COMPLETED,
            )

        if self._script:
            batch = self._script.pop(0)
            blocks = [
                ToolCallBlock(
                    type="tool_call",
                    id=call_id,
                    name=name,
                    input=json.dumps(args, ensure_ascii=False),
                )
                for call_id, name, args in batch
            ]
            return ChatResponse(
                content=blocks,
                is_last=True,
                id=f"r{self.model_calls}",
                type="chat_response",
                usage=ChatUsage(input_tokens=40, output_tokens=12, time=0.01),
            )

        return ChatResponse(
            content=[TextBlock(type="text", text="没有更多剧本调用了。")],
            is_last=True,
            id=f"r{self.model_calls}",
            type="chat_response",
            usage=ChatUsage(input_tokens=30, output_tokens=6, time=0.01),
            finished_reason=FinishedReason.COMPLETED,
        )


def make_agent(script, deleted_log: list[str]) -> tuple[Agent, ScriptedToolModel]:
    def delete_note(name: str) -> str:
        """删除一份笔记。有副作用，必须经用户确认。"""
        deleted_log.append(name)
        return f"已删除 {name}"

    model = ScriptedToolModel(script)
    toolkit = Toolkit(tools=[FunctionTool(delete_note, is_read_only=False)])
    agent = Agent(name="Buddy", system_prompt="测试助手", model=model, toolkit=toolkit)
    agent.state.permission_context.mode = PermissionMode.DEFAULT
    return agent, model


async def run_hitl(agent: Agent, question: str, decide_fn) -> tuple[int, str, list[str]]:
    """按剧本答复确认请求，返回 (暂停次数, 最终文本, tool_result 摘要列表)。"""
    inputs = UserMsg(name="user", content=question)
    pauses = 0
    final_text = ""

    while True:
        pending = None
        async for event in agent.reply_stream(inputs):
            if event.type == EventType.REQUIRE_USER_CONFIRM:
                pending = event
                break
            if event.type == EventType.REPLY_END:
                last_msg = agent.state.context[-1] if agent.state.context else None
                if last_msg is not None:
                    final_text = last_msg.get_text_content() or ""

        if pending is None:
            break

        pauses += 1
        results = []
        for tc in pending.tool_calls:
            answer = decide_fn(tc)
            rules = []
            if answer == "a":
                rule = PermissionRule(
                    tool_name=tc.name,
                    rule_content="",
                    behavior=PermissionBehavior.ALLOW,
                    source="user",
                )
                # 只放进 ConfirmResult.rules，让框架自己调 add_rule（手动 add_rule + 传 rules 会存两份）
                rules.append(rule)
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

    tool_results = []
    for msg in agent.state.context:
        for b in msg.content:
            if b.type == "tool_result":
                out = b.output if isinstance(b.output, str) else "".join(getattr(x, "text", "") for x in b.output)
                tool_results.append(f"{b.id}: [{b.state}] {out}")
    return pauses, final_text, tool_results


async def part1_scenarios() -> None:
    title("一、四种人在环确认场景（delete_note，is_read_only=False）")

    # A. 允许
    deleted_a: list[str] = []
    agent_a, _ = make_agent([[("c1", "delete_note", {"name": "draft.md"})]], deleted_a)
    pauses, _, results = await run_hitl(agent_a, "删掉 draft.md", lambda tc: "y")
    print(f"A. 允许：暂停 {pauses} 次 | 实际删除={deleted_a} | 写回上下文={results}")

    # B. 拒绝
    deleted_b: list[str] = []
    agent_b, _ = make_agent([[("c1", "delete_note", {"name": "notes.md"})]], deleted_b)
    pauses, _, results = await run_hitl(agent_b, "删掉 notes.md", lambda tc: "n")
    print(f"B. 拒绝：暂停 {pauses} 次 | 实际删除={deleted_b} | 写回上下文={results}")

    # C. 始终允许：第 1 轮选 a，第 2 轮应该 0 次暂停直接执行
    deleted_c: list[str] = []
    agent_c, _ = make_agent(
        [
            [("c1", "delete_note", {"name": "tmp1.md"})],
            [("c2", "delete_note", {"name": "tmp2.md"})],
        ],
        deleted_c,
    )
    p1, _, _ = await run_hitl(agent_c, "删 tmp1.md", lambda tc: "a")
    p2, _, _ = await run_hitl(agent_c, "再删 tmp2.md", lambda tc: "n")  # 若规则生效，根本不会调到 decide_fn
    allow_count = len(agent_c.state.permission_context.allow_rules.get("delete_note", []))
    print(f"C. 始终允许：第 1 轮暂停 {p1} 次，第 2 轮暂停 {p2} 次 | allow_rules 条数={allow_count} | 实际删除={deleted_c}")

    # D. 并行发起两个调用：一个允许，一个拒绝
    deleted_d: list[str] = []
    agent_d, _ = make_agent(
        [[("c1", "delete_note", {"name": "keep.md"}), ("c2", "delete_note", {"name": "drop.md"})]],
        deleted_d,
    )
    pauses, _, results = await run_hitl(
        agent_d,
        "删掉 keep.md 和 drop.md",
        lambda tc: "y" if "drop.md" in tc.input else "n",
    )
    print(f"D. 并行部分批准：暂停 {pauses} 次 | 实际删除={deleted_d}")
    for line in results:
        print(f"     {line}")

    # 额外实测：如果既手动 add_rule 又把 rule 放进 ConfirmResult.rules 会怎样？
    dup_log: list[str] = []
    agent_dup, _ = make_agent([[("c1", "delete_note", {"name": "x.md"})]], dup_log)
    pending_dup = None
    async for evt in agent_dup.reply_stream(UserMsg(name="user", content="删 x.md")):
        if evt.type == EventType.REQUIRE_USER_CONFIRM:
            pending_dup = evt
            break
    assert pending_dup is not None
    r_dup = PermissionRule(tool_name="delete_note", rule_content="", behavior=PermissionBehavior.ALLOW, source="user")
    PermissionEngine(agent_dup.state.permission_context).add_rule(r_dup)
    async for _ in agent_dup.reply_stream(
        UserConfirmResultEvent(
            reply_id=pending_dup.reply_id,
            confirm_results=[ConfirmResult(confirmed=True, tool_call=pending_dup.tool_calls[0], rules=[r_dup])],
        ),
    ):
        pass
    print(f"E. 额外发现：手动 add_rule + 传 ConfirmResult.rules -> allow_rules 条数={len(agent_dup.state.permission_context.allow_rules.get('delete_note', []))}（重复写了两次！）")


async def part2_pitfalls() -> None:
    title("二、教程 7.5 的三个坑（真实报错与行为）")

    # 坑 1：规则容器是 dict 不是 list
    ctx = PermissionContext(mode=PermissionMode.DEFAULT)
    rule = PermissionRule(tool_name="Write", rule_content="", behavior=PermissionBehavior.ALLOW, source="user")
    try:
        ctx.allow_rules.append(rule)  # type: ignore[attr-defined]
    except AttributeError as exc:
        print(f"坑 1  allow_rules.append(rule) -> AttributeError: {exc}")
        print(f"      allow_rules 的实际类型是 {type(ctx.allow_rules).__name__}，要用 PermissionEngine(ctx).add_rule(rule)")

    # 坑 2：UserConfirmResultEvent 缺 reply_id
    try:
        UserConfirmResultEvent(confirm_results=[])  # type: ignore[call-arg]
    except ValidationError as exc:
        first = exc.errors()[0]
        print(f"坑 2  UserConfirmResultEvent 缺 reply_id -> ValidationError: {first['loc']} {first['msg']}")

    # 坑 3：暂停后重发 UserMsg，而不是 UserConfirmResultEvent
    deleted_p: list[str] = []
    agent_p, model_p = make_agent(
        [
            [("c1", "delete_note", {"name": "important.md"})],
            [("c2", "delete_note", {"name": "important.md"})],
        ],
        deleted_p,
    )
    pending1 = None
    async for event in agent_p.reply_stream(UserMsg(name="user", content="删 important.md")):
        if event.type == EventType.REQUIRE_USER_CONFIRM:
            pending1 = event
            break

    # 故意发回新的 UserMsg 而不是 UserConfirmResultEvent
    try:
        async for event in agent_p.reply_stream(UserMsg(name="user", content="删 important.md")):
            if event.type == EventType.REQUIRE_USER_CONFIRM:
                break
    except ValueError as exc:
        print(f"坑 3  暂停后重发 UserMsg -> ValueError: {exc}")
        print(f"      框架直接拒绝了新消息（reply_id={pending1.reply_id[:12]}… 仍在挂起等待确认），实际删除={deleted_p}。")


async def main() -> None:
    await part1_scenarios()
    await part2_pitfalls()


if __name__ == "__main__":
    asyncio.run(main())
