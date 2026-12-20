"""我的小实验：max_iters 用完的那一刻，历史长什么样

对应第 4 章 4.5。用一个永远查不到结果的工具，让循环转满 3 圈，每转完一圈都把历史打印出来。
第 3 圈结束时能亲眼看到：最后一条是工具结果，后面没有模型的最终答复。

然后对比两种收场：
  · 手写版：直接停，甩一句固定的失败说明
  · 框架的做法（这里用手写代码模仿）：再问一次，不带工具，再塞一句提示，逼模型用文字交答案

默认用假模型：不联网、不耗 key，先把流程走一遍。
想看真模型：python practice/ch04/exp04_history_at_the_limit.py --real
"""

import asyncio
import json
import os
import sys

from dotenv import load_dotenv

load_dotenv(override=True)

MAX_ITERS = 3
QUESTION = "帮我盯着信号，一直查到它来为止，来了告诉我。"
SYSTEM_PROMPT = "你叫 LH。用户让你等信号时，你必须反复调用 check_signal，直到它返回 OK 才能回答。"

# 框架撞上限时塞的那句提示（原文是英文，这里是意思）。框架内部存成一个 hint 块，
# 发给模型时翻译成一条 user 消息，所以这里直接用 user。
REMINDER = (
    "<system-reminder>你已经用完了 3 轮推理-行动。总结一下到目前为止的发现，"
    "用文字给出最终答案。不要调用任何工具。</system-reminder>"
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "check_signal",
            "description": "查询后台信号是否已经到达。用户要求等待或确认信号时必须调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]


def check_signal() -> str:
    """永远查不到结果的工具。"""
    return "还没有信号。请稍后再查一次。"


REGISTRY = {"check_signal": check_signal}


# ---------------------------------------------------------------------------
# 两个模型，接口一样：chat(messages, tools) -> (它说的话, 它要调的工具列表)
# ---------------------------------------------------------------------------
class FakeModel:
    """假模型：有工具就永远要调 check_signal；没有工具就只能说话。"""

    def __init__(self) -> None:
        self.asked = 0  # 被问了几次

    async def chat(self, messages: list, tools: list | None) -> tuple:
        self.asked += 1
        if tools:
            print(f"    第 {self.asked} 次问模型（带着工具）：它要调 check_signal")
            return None, [{"id": f"call_{self.asked}", "name": "check_signal", "arguments": "{}"}]
        print(f"    第 {self.asked} 次问模型（没带工具）：它没工具可调，只能说话")
        return f"信号一直没来，我查了 {MAX_ITERS} 次都没有。", []


class RealModel:
    """真模型：直接调 DeepSeek 的 OpenAI 兼容接口，不经过 AgentScope。"""

    def __init__(self) -> None:
        from openai import AsyncOpenAI  # 只有 --real 时才需要

        self.client = AsyncOpenAI(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        )
        self.model = os.getenv("OPENAI_MODEL", "")
        self.asked = 0

    async def chat(self, messages: list, tools: list | None) -> tuple:
        self.asked += 1
        kwargs = {"model": self.model, "messages": messages}
        if tools:
            kwargs["tools"] = tools  # 收尾那次不带 tools，等于框架把 tool_choice 设成 none
        response = await self.client.chat.completions.create(**kwargs)
        message = response.choices[0].message
        calls = [
            {"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments}
            for tc in message.tool_calls or []
        ]
        how = "带着工具" if tools else "没带工具"
        what = "它要调 " + "、".join(c["name"] for c in calls) if calls else "它说话了"
        print(f"    第 {self.asked} 次问模型（{how}）：{what}")
        return message.content, calls


def dump(messages: list, title: str) -> None:
    """把历史一条条打出来。"""
    print(f"\n--- {title}。历史现在 {len(messages)} 条：")
    for i, m in enumerate(messages):
        role = m["role"]
        if role == "system":
            print(f"  [{i}] system     （人设，略）")
        elif role == "user" and m["content"].startswith("<system-reminder>"):
            print(f"  [{i}] user       框架塞的提示：{m['content'][:40]}…")
        elif role == "user":
            print(f"  [{i}] user       {m['content']!r}")
        elif role == "assistant" and m.get("tool_calls"):
            names = "、".join(f"{c['function']['name']}（编号 {c['id']}）" for c in m["tool_calls"])
            said = f"，顺带说了 {m['content']!r}" if m.get("content") else ""
            print(f"  [{i}] assistant  它要调工具：{names}{said}")
        elif role == "assistant":
            print(f"  [{i}] assistant  它说的话：{m['content']!r}")
        elif role == "tool":
            print(f"  [{i}] tool       {m['content']!r}，回答的是编号 {m['tool_call_id']}")


async def run(model, wrap_up: bool) -> None:
    """转圈。wrap_up=False 是手写版的收场，True 是框架的收场。"""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": QUESTION},
    ]
    dump(messages, "开始")

    for i in range(1, MAX_ITERS + 1):  # 一圈 = 问一次模型 + 把它要的工具执行完
        content, calls = await model.chat(messages, TOOLS)

        if not calls:  # 模型不要工具了 = 它给出了最终答复，循环正常结束
            messages.append({"role": "assistant", "content": content})
            dump(messages, f"第 {i} 圈：模型直接回答了，循环正常结束")
            return

        # 它说的话和它要调的工具，一起作为一条 assistant 消息存回历史
        messages.append(
            {
                "role": "assistant",
                "content": content,
                "tool_calls": [
                    {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                    for c in calls
                ],
            },
        )
        # 执行工具，结果带着同一个编号回填
        for c in calls:
            func = REGISTRY.get(c["name"])
            result = func(**json.loads(c["arguments"] or "{}")) if func else f"没有名为 {c['name']} 的工具"
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": result})
        dump(messages, f"第 {i} 圈结束")

    # 走到这儿 = max_iters 用完了
    last = messages[-1]
    print(f"\n{MAX_ITERS} 圈用完了。看一眼历史：最后一条是 {last['role']}，是工具结果，不是模型的最终答复。")

    if not wrap_up:
        print("手写版的收场：直接停。")
        print(f"  用户拿到的是：'（循环转满 {MAX_ITERS} 轮仍未收敛，任务没有完成。可以把 max_iters 调大后重试）'")
        print(f"  模型总共被问了 {model.asked} 次。")
        return

    print("框架的收场：再问一次。这次不带工具，先塞一句提示。")
    messages.append({"role": "user", "content": REMINDER})
    content, _ = await model.chat(messages, None)
    messages.append({"role": "assistant", "content": content})
    dump(messages, "收尾那次之后")
    print(f"\n模型总共被问了 {model.asked} 次 = {MAX_ITERS} + 1，多的那次就是收尾。")
    print("框架会把 finished_reason 记成 exceed_max_iters：这份答复是被拦下来时硬挤出来的。")


async def main() -> None:
    if "--real" in sys.argv:
        print("用真模型跑一遍，看框架的收场方式（约 4 次调用）")
        await run(RealModel(), wrap_up=True)
        return

    print("用假模型走一遍（不联网、不耗 key）")
    print("=" * 64)
    print("一、转满 3 圈，然后像手写版那样直接停")
    print("=" * 64)
    await run(FakeModel(), wrap_up=False)
    print()
    print("=" * 64)
    print("二、同样转满 3 圈，换成框架的收场方式")
    print("=" * 64)
    await run(FakeModel(), wrap_up=True)
    print()
    print("想看真模型是不是也这样：python practice/ch04/exp04_history_at_the_limit.py --real")


if __name__ == "__main__":
    asyncio.run(main())
