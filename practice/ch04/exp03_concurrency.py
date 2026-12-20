"""我的小实验：两个工具，框架是同时跑还是排队跑？

对应第 4 章 4.4 末尾：两个瞬时返回的工具，从时间线上看不出是并发还是排队。
所以这里让两个工具各等 0.5 秒，再把 is_concurrency_safe 一开一关，各跑一遍，
看两个结果相差多少毫秒。

运行：python practice/ch04/exp03_concurrency.py
"""

import asyncio
import os
import time

from dotenv import load_dotenv

from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.tool import FunctionTool, Toolkit

load_dotenv(override=True)

SLEEP = 0.5  # 每个工具故意等这么久，不然快到看不出区别
QUESTION = "同时 ping 一下 A 和 B 两个服务，告诉我各自通没通。"


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
    )


# 两个慢工具：各等 0.5 秒才返回。写成 async def，等的时候就不会卡住别人
async def ping_a() -> str:
    """Ping 服务 A，返回是否连通。用户要检查服务通不通时使用本工具。"""
    await asyncio.sleep(SLEEP)
    return "A 通了"


async def ping_b() -> str:
    """Ping 服务 B，返回是否连通。用户要检查服务通不通时使用本工具。"""
    await asyncio.sleep(SLEEP)
    return "B 通了"


def build_agent(concurrency_safe: bool) -> Agent:
    toolkit = Toolkit(
        tools=[
            FunctionTool(ping_a, is_concurrency_safe=concurrency_safe, is_read_only=True),
            FunctionTool(ping_b, is_concurrency_safe=concurrency_safe, is_read_only=True),
        ],
    )
    return Agent(name="lathan", system_prompt="你叫 LH，回答简短。", model=build_model(), toolkit=toolkit)


async def run(concurrency_safe: bool) -> tuple[dict, dict]:
    """跑一遍，打印每次「要工具」和「结果回来」的时刻。"""
    agent = build_agent(concurrency_safe)
    start = time.perf_counter()
    names: dict[str, str] = {}  # tool_call_id -> 工具名
    call_times: dict[str, float] = {}
    result_times: dict[str, float] = {}

    stream = agent.reply_stream(UserMsg(name="user", content=QUESTION))
    try:
        async for event in stream:
            kind = event.type.value
            now = (time.perf_counter() - start) * 1000
            if kind == "TOOL_CALL_START":
                names[event.tool_call_id] = event.tool_call_name
                call_times[event.tool_call_id] = now
                print(f"  {now:7.0f}ms  它要调 {event.tool_call_name}")
            elif kind == "TOOL_RESULT_END":
                result_times[event.tool_call_id] = now
                print(f"  {now:7.0f}ms  {names.get(event.tool_call_id, '?')} 的结果回来了")
    finally:
        await stream.aclose()
    return call_times, result_times


def judge(call_times: dict, result_times: dict) -> str:
    """根据时刻判断：这次能不能看出并发，相差多少。"""
    if len(result_times) < 2:
        return "这次模型没调两个工具，看不出并发。再跑一次。"
    ids = list(result_times)
    gap = abs(result_times[ids[0]] - result_times[ids[1]])
    # 两次「要工具」都发生在第一个结果回来之前，才算同一轮要的
    same_round = all(t < min(result_times.values()) for t in call_times.values())
    if not same_round:
        return f"两个结果相差 {gap:.0f}ms，但模型是分两轮要的（先问 A，看到结果才要 B），看不出并发。再跑一次。"
    return f"同一轮要了两个工具，结果相差 {gap:.0f}ms（每个工具要等 {SLEEP * 1000:.0f}ms）"


async def main() -> None:
    print(f"[你] {QUESTION}")
    print(f"每个工具故意等 {SLEEP} 秒。同一轮要的两个工具，结果相差接近 0 就是同时跑，接近 {SLEEP * 1000:.0f}ms 就是排队跑。")

    results = {}
    for safe in (True, False):
        print()
        print(f"=== is_concurrency_safe={safe}（{'允许同时跑' if safe else '必须排队跑'}）===")
        call_times, result_times = await run(safe)
        results[safe] = judge(call_times, result_times)
        print("  ", results[safe])

    print()
    print("两次对照：")
    for safe, text in results.items():
        print(f"  is_concurrency_safe={safe}: {text}")


if __name__ == "__main__":
    asyncio.run(main())
