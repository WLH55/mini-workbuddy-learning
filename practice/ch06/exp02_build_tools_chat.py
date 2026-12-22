"""我的小实验：跟一个挂了「自己造的工具」的助手聊天

对应第 6 章 6.2 / 6.3 / 6.4。两个自己造的工具挂在一起：
  · word_frequency    写法一：普通函数包成 FunctionTool（统计词频）
  · calc_quote        写法二：继承 ToolBase（按规则算报价，Pydantic 校验参数）

calc_quote 有意思的地方：参数有取值范围（单价 > 0、折扣 0~1）。传错了，
校验在干活之前拦下来，回给模型一条「参数不对，请改了再试」。
所以你可以故意传个非法折扣，看模型收到报错之后怎么办——错误是下一轮的输入。

每聊一句打印时间线和纸条（调了什么工具、框架回了什么）。
命令：/tools 看说明书，/memory 看记忆，/exit 退出。

可以试试：
  统计这段话的词频：数据 数据 清洗 清洗 清洗 报表 导出
  算一下报价：单价 50，数量 120，打九折
  算一下报价：单价 50，数量 120，折扣 1.5          ← 故意传非法值

运行：python practice/ch06/exp02_build_tools_chat.py
"""

import asyncio
import json
import os
import time

from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import OpenAICredential
from agentscope.message import TextBlock, UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import PermissionBehavior, PermissionDecision
from agentscope.tool import FunctionTool, ToolBase, ToolChunk, Toolkit

load_dotenv(override=True)

EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "q"}
SYSTEM_PROMPT = (
    "你叫 LH，回答简短。遇到统计词频、算报价这类请求时必须调用对应的工具，"
    "不要自己算。工具报参数错误时，看清错误信息，改对参数再调一次。"
)

DEPTH = {
    "REPLY_START": 0,
    "REPLY_END": 0,
    "EXCEED_MAX_ITERS": 0,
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


# ---------------------------------------------------------------------------
# 写法一：普通函数包成 FunctionTool
# ---------------------------------------------------------------------------
def word_frequency(text: str, top_n: int = 5) -> str:
    """统计一段文本里出现频率最高的词。

    当用户要统计词频、看哪些词出现最多时使用本工具。不要自己数，必须调用本工具。

    Args:
        text: 待统计的文本。
        top_n: 返回前几名，默认 5。
    """
    import re
    from collections import Counter

    words = re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z]{3,}", text.lower())
    if not words:
        return "没有统计到有效的词。"
    counter = Counter(words).most_common(max(1, min(top_n, 20)))
    return "、".join(f"{w}×{c}" for w, c in counter)


# ---------------------------------------------------------------------------
# 写法二：继承 ToolBase。参数用 Pydantic 定义，校验在干活之前
# ---------------------------------------------------------------------------
class QuoteInput(BaseModel):
    """算报价的参数。"""

    unit_price: float = Field(gt=0, description="单价，必须大于 0")
    quantity: int = Field(ge=1, description="数量，至少 1 件")
    discount: float = Field(default=0.0, ge=0, le=1, description="折扣，0 到 1 的小数，例如 0.1 表示打九折")


class QuoteTool(ToolBase):
    """按公司规则算报价：总价 = 单价 × 数量 ×（1 − 折扣）。只读，不写任何东西。"""

    def __init__(self) -> None:
        super().__init__()
        self.name = "calc_quote"
        self.description = (
            "按公司规则计算报价总额（单价 × 数量 ×（1 − 折扣））。"
            "当用户要算价格、报价、合计金额时使用本工具。不要自己乘，必须调用本工具。"
        )
        self.input_schema = QuoteInput.model_json_schema()
        self.is_read_only = True
        self.is_concurrency_safe = True

    async def check_permissions(self, *_args, **_kwargs) -> PermissionDecision:
        return PermissionDecision(behavior=PermissionBehavior.ALLOW, message="calc_quote 是只读工具，放行。")

    async def call(self, **kwargs):
        # 校验放在干活之前；报错信息写给模型看，告诉它该怎么改
        try:
            args = QuoteInput(**kwargs)
        except ValidationError as exc:
            errors = "；".join(f"{e['loc'][0]}：{e['msg']}" for e in exc.errors())
            yield ToolChunk(
                content=[TextBlock(text=f"参数不对，改了再调一次。{errors}")],
                state="error",
                is_last=True,
            )
            return

        total = args.unit_price * args.quantity * (1 - args.discount)
        yield ToolChunk(
            content=[TextBlock(text=f"总价 {total:.2f} 元（单价 {args.unit_price} × 数量 {args.quantity} × 折扣 {args.discount}）")],
            state="success",
            is_last=True,
        )


def build_toolkit() -> Toolkit:
    return Toolkit(
        tools=[
            FunctionTool(word_frequency, is_read_only=True),
            QuoteTool(),
        ],
    )


def short(value: object, width: int = 70) -> str:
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


def payload(event) -> str:
    """每个事件只挑最值得看的一个字段。"""
    kind = event.type.value
    if kind == "TOOL_CALL_START":
        return getattr(event, "tool_call_name", "") or ""
    if kind == "TOOL_RESULT_END":
        return str(getattr(event, "state", "") or "")
    if kind == "MODEL_CALL_END":
        return f"in={getattr(event, 'input_tokens', 0)} out={getattr(event, 'output_tokens', 0)}"
    if kind == "REPLY_END":
        return str(getattr(event, "finished_reason", "") or "")
    return ""


async def chat_once(agent: Agent, text: str) -> None:
    """聊一句：先打印时间线，再打印这一轮存进记忆的纸条。"""
    start = time.perf_counter()
    stats = {"model": 0, "tool": 0, "in": 0, "out": 0}
    reason = ""

    print("时间线：")
    stream = agent.reply_stream(UserMsg(name="user", content=text))
    try:
        async for event in stream:
            kind = event.type.value
            if kind == "MODEL_CALL_START":
                stats["model"] += 1
            elif kind == "TOOL_CALL_START":
                stats["tool"] += 1
            elif kind == "MODEL_CALL_END":
                stats["in"] += getattr(event, "input_tokens", 0) or 0
                stats["out"] += getattr(event, "output_tokens", 0) or 0
            elif kind == "REPLY_END":
                reason = str(getattr(event, "finished_reason", "") or "")

            if kind not in DEPTH:
                continue
            elapsed = (time.perf_counter() - start) * 1000
            print(f"{elapsed:8.0f}ms  {'  ' * DEPTH[kind]}{kind:<20} {payload(event)}")
    finally:
        await stream.aclose()

    print("这一轮存进记忆的纸条：")
    for msg in agent.state.context[-3:]:  # 只看最近几条，历史长了也不刷屏
        for block in msg.content:
            kind = block.type
            if kind == "tool_call":
                print(f"  它递出：调 {block.name}，参数 {short(pretty_args(block.input), 110)}")
            elif kind == "tool_result":
                print(f"  框架回填：[{block.state}] {short(result_text(block), 100)!r}")
            elif kind == "text" and block.text.strip():
                print(f"  它说：{short(block.text, 60)!r}")

    total = (time.perf_counter() - start) * 1000
    print(
        f"汇总：模型调用 {stats['model']} 次 | 工具调用 {stats['tool']} 次"
        f" | token in={stats['in']} out={stats['out']} | 耗时 {total:.0f}ms",
    )
    if reason and reason != "completed":
        print(f"注意：这轮没正常结束，finished_reason={reason}")


async def print_tools(toolkit: Toolkit) -> None:
    print("模型眼里的工具说明书：")
    for schema in await toolkit.get_tool_schemas():
        fn = schema.get("function", schema)
        params = fn.get("parameters", {}).get("properties", {})
        print(f"  · {fn.get('name')}   参数：{list(params) or '无'}")
        print(f"    {fn.get('description', '').splitlines()[0]}")


async def main() -> None:
    toolkit = build_toolkit()
    agent = Agent(
        name="lathan",
        system_prompt=SYSTEM_PROMPT,
        model=build_model(),
        toolkit=toolkit,
        react_config=ReActConfig(max_iters=6),
    )
    print("LH 已就位（exp02：聊自己造的工具。/tools 看说明书，/memory 看记忆，/exit 退出）")
    print("试试：统计这段话的词频：数据 数据 清洗 清洗 清洗 报表 导出")
    print("      算一下报价：单价 50，数量 120，打九折")
    print("      算一下报价：单价 50，数量 120，折扣 1.5   ← 故意传非法值，看它怎么办")

    while True:  # 对话循环：读一行 -> 聊一句 -> 打印这一轮的过程，直到退出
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
        if text.lower() == "/tools":
            await print_tools(toolkit)
            continue
        if text.lower() == "/memory":
            print(f"记忆列表现在 {len(agent.state.context)} 条。")
            continue

        try:
            await chat_once(agent, text)
        except Exception as exc:  # noqa: BLE001
            print(f"[出错] {type(exc).__name__}: {str(exc)[:300]}")
            print("      如果是在说模型不支持 tools，把 .env 里的 OPENAI_MODEL 换成 deepseek-chat 再试。")


if __name__ == "__main__":
    asyncio.run(main())
