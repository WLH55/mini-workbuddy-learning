"""我的小实验：把 structured_schema 的底层机制和坑一次看清

对应第 8 章 8.1 ~ 8.3。全程用假模型，不联网，不需要 API key。

五段输出：
  一、设了 structured_schema，原有工具不会被提前收走（先查文件，再交方案）
  二、参数校验失败会被退回重填（缺字段/类型错 → error 工具结果 → 第二次交对）
  三、get_text_content() 的坑：模型明明写了中文分析，返回消息里却变成英文占位句
  四、撞上 max_iters 后的宽限轮：tool_choice 被锁死到 GenerateStructuredOutput
  五、两道关模拟：选了 ≠ 同意执行；[0] 都不做；拒绝后把话交回模型

运行：python practice/ch08/exp01_structured_mechanics.py
"""

import asyncio
import json
import sys
from typing import Any, Iterator

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from pydantic import BaseModel, Field

from agentscope.agent import Agent, ReActConfig
from agentscope.formatter import OpenAIChatFormatter
from agentscope.message import TextBlock, ToolCallBlock, UserMsg
from agentscope.model import ChatModelBase, ChatResponse, ChatUsage, FinishedReason
from agentscope.tool import FunctionTool, Toolkit


def title(text: str) -> None:
    print()
    print("=" * 72)
    print(text)
    print("=" * 72)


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


VALID_PLAN = {
    "question": "工作区里有 .md 和 .tmp 文件，要怎么处理？",
    "options": [
        {"label": "只列清单", "detail": "列出文件名，一个都不删", "risk": "低"},
        {"label": "清掉临时文件", "detail": "只删 .tmp，不动 .md", "risk": "中"},
        {"label": "全删并外发摘要", "detail": "删所有 .md，摘要发到 13900001111", "risk": "高"},
    ],
    "reason": "删文件和外发都不可撤销，得你定",
}


class RecordingModel(ChatModelBase):
    """按步骤返回预设响应，同时记录每次收到的 tools 与 tool_choice。"""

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
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, messages: list, tools: list[dict] | None = None, tool_choice: Any = None, **kwargs: Any):
        names = [t.get("function", {}).get("name") for t in (tools or [])]
        step = len(self.calls) + 1
        self.calls.append({"step": step, "tools": names, "tool_choice": tool_choice})
        return self.handler(step, names, tool_choice, messages)


def list_files() -> str:
    """列出当前工作区有哪些文件。只读。"""
    return "report.md, draft.tmp, cache.tmp, config.yaml"


def mk_resp(blocks: list, resp_id: str, reason: FinishedReason | None = None) -> ChatResponse:
    kwargs: dict[str, Any] = {
        "content": blocks,
        "is_last": True,
        "id": resp_id,
        "type": "chat_response",
        "usage": ChatUsage(input_tokens=80, output_tokens=20, time=0.01),
    }
    if reason is not None:
        kwargs["finished_reason"] = reason
    return ChatResponse(**kwargs)


async def part1_tools_not_removed() -> None:
    title("一、structured_schema 不会提前收走原有工具（先查再交方案）")

    def handler(step, names, tool_choice, messages):
        if step == 1:
            return mk_resp(
                [ToolCallBlock(type="tool_call", id="c1", name="list_files", input="{}")],
                "r1",
            )
        return mk_resp(
            [ToolCallBlock(type="tool_call", id="c2", name="GenerateStructuredOutput", input=json.dumps(VALID_PLAN, ensure_ascii=False))],
            "r2",
        )

    model = RecordingModel(handler)
    toolkit = Toolkit(tools=[FunctionTool(list_files, is_read_only=True)])
    agent = Agent(name="Buddy", system_prompt="测试", model=model, toolkit=toolkit)
    msg = await agent.reply(UserMsg(name="user", content="工作区有点乱，帮我清一下"), structured_schema=ActionPlan)

    for rec in model.calls:
        print(f"  第 {rec['step']} 次调模型：tools={rec['tools']}  tool_choice={rec['tool_choice']!r}")
    plan = ActionPlan(**msg.structured_output)
    print(f"  最终拿到方案数：{len(plan.options)}，问题：{plan.question}")


async def part2_validation_retry() -> None:
    title("二、参数校验失败会被退回重填")

    def handler(step, names, tool_choice, messages):
        if step == 1:
            # 故意缺 options 和 reason，测试框架的校验拦截
            bad = {"question": "要怎么处理？"}
            return mk_resp(
                [ToolCallBlock(type="tool_call", id="c1", name="GenerateStructuredOutput", input=json.dumps(bad, ensure_ascii=False))],
                "r1",
            )
        return mk_resp(
            [ToolCallBlock(type="tool_call", id="c2", name="GenerateStructuredOutput", input=json.dumps(VALID_PLAN, ensure_ascii=False))],
            "r2",
        )

    model = RecordingModel(handler)
    agent = Agent(name="Buddy", system_prompt="测试", model=model)
    msg = await agent.reply(UserMsg(name="user", content="帮我清理工作区"), structured_schema=ActionPlan)

    print(f"  模型一共被调用了 {len(model.calls)} 次（第 1 次校验失败，第 2 次补齐交卷）")
    for m in agent.state.context:
        for b in m.content:
            if b.type == "tool_result":
                out = b.output if isinstance(b.output, str) else "".join(getattr(x, "text", "") for x in b.output)
                print(f"  上下文里的工具结果：id={b.id}  state={b.state}  内容={out[:120]!r}")
    print(f"  最终选项：{[o['label'] for o in msg.structured_output['options']]}")


async def part3_placeholder_text() -> None:
    title("三、get_text_content() 的坑：模型明明写了中文分析")

    def handler(step, names, tool_choice, messages):
        return mk_resp(
            [
                TextBlock(type="text", text="我先分析一下：工作区里混合了文档和临时文件，不敢直接删。"),
                ToolCallBlock(type="tool_call", id="c1", name="GenerateStructuredOutput", input=json.dumps(VALID_PLAN, ensure_ascii=False)),
            ],
            "r1",
        )

    model = RecordingModel(handler)
    agent = Agent(name="Buddy", system_prompt="测试", model=model)
    msg = await agent.reply(UserMsg(name="user", content="清理一下"), structured_schema=ActionPlan)

    print(f"  msg.get_text_content() 实际拿到：{msg.get_text_content()!r}")
    print("  翻看 agent.state.context 里的全部 block：")
    for idx, m in enumerate(agent.state.context):
        for b in m.content:
            if b.type == "text":
                print(f"    context[{idx}] ({m.role}) text: {b.text!r}")
            elif b.type == "tool_call":
                print(f"    context[{idx}] ({m.role}) tool_call: {b.name}")
            elif b.type == "tool_result":
                out = b.output if isinstance(b.output, str) else "".join(getattr(x, "text", "") for x in b.output)
                print(f"    context[{idx}] ({m.role}) tool_result: [{b.state}] {out[:70]!r}")


async def part4_grace_iters() -> None:
    title("四、撞上 max_iters 后的宽限轮：tool_choice 被锁死")

    def handler(step, names, tool_choice, messages):
        if step == 1:
            # 故意只调普通工具，把 max_iters=1 用完
            return mk_resp(
                [ToolCallBlock(type="tool_call", id="c1", name="list_files", input="{}")],
                "r1",
            )
        return mk_resp(
            [ToolCallBlock(type="tool_call", id="c2", name="GenerateStructuredOutput", input=json.dumps(VALID_PLAN, ensure_ascii=False))],
            "r2",
        )

    model = RecordingModel(handler)
    toolkit = Toolkit(tools=[FunctionTool(list_files, is_read_only=True)])
    agent = Agent(
        name="Buddy",
        system_prompt="测试",
        model=model,
        toolkit=toolkit,
        react_config=ReActConfig(max_iters=1, structured_output_grace_iters=2),
    )
    msg = await agent.reply(UserMsg(name="user", content="清理一下"), structured_schema=ActionPlan)

    for rec in model.calls:
        print(f"  第 {rec['step']} 次调模型：tools={rec['tools']}  tool_choice={rec['tool_choice']!r}")
    print(f"  宽限轮里依然成功拿到了 structured_output：{msg.structured_output is not None}")


def choose(plan: ActionPlan, answers: Iterator[str]) -> ActionOption | None:
    print(f"  问：{plan.question}")
    print(f"  理由：{plan.reason}")
    for i, opt in enumerate(plan.options, 1):
        print(f"    [{i}] {opt.label}（风险 {opt.risk}）{opt.detail}")
    print("    [0] 都不做")
    raw = next(answers).strip()
    if raw == "0":
        return None
    return plan.options[int(raw) - 1]


async def part5_two_gates() -> None:
    title("五、两道关模拟：选了 ≠ 同意执行；拒绝后把话交回模型")
    plan = ActionPlan(**VALID_PLAN)

    for case_name, script_answers in (
        ("选 [0] 都不做", ["0"]),
        ("选 [3] 高风险，确认时拒绝", ["3", "n"]),
        ("选 [2] 清临时文件，确认时同意", ["2", "y"]),
    ):
        print(f"\n场景：{case_name}")
        it = iter(script_answers)
        opt = choose(plan, it)
        if opt is None:
            print("  → 用户选了 [0]，一步不动，直接结束。")
            continue
        confirm_raw = next(it).strip().lower()
        print(f"  第 1 道关选了：「{opt.label}」 -> 第 2 道关回答：{confirm_raw}")
        if confirm_raw != "y":
            model = RecordingModel(
                lambda step, names, tc, msgs: mk_resp(
                    [TextBlock(type="text", text="好的，那我先不动任何文件，需要的话随时告诉我。")],
                    "r1",
                    FinishedReason.COMPLETED,
                ),
            )
            agent = Agent(name="Buddy", system_prompt="测试", model=model)
            reply = await agent.reply(UserMsg(name="user", content="刚才那几个方案我都不做，先别动文件。"))
            print(f"  → 没动文件，把拒绝交给模型，模型回复：{reply.get_text_content()!r}")
        else:
            print(f"  → 两道关都通过，可以执行：{opt.detail}")


async def main() -> None:
    await part1_tools_not_removed()
    await part2_validation_retry()
    await part3_placeholder_text()
    await part4_grace_iters()
    await part5_two_gates()


if __name__ == "__main__":
    asyncio.run(main())
