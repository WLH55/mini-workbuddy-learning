"""我的小实验：把循环故意写坏，看它怎么死、又怎么活

对应第 4 章 4.1.2 ~ 4.1.4（圈里最容易写错的四件事）。三部分：
  一、不耗 key。三种"坏掉的工具调用"，手写循环和框架各是怎么处理的
  二、要 key。把历史存错，看 API 怎么骂：漏存 assistant 消息 / tool_call_id 配错
  三、要 key。工具炸了，接住以后把错误回给模型，看它能不能自己想办法

运行：python practice/ch04/exp01_break_the_loop.py
"""

import asyncio
import json
import os
from datetime import datetime

from dotenv import load_dotenv
from openai import AsyncOpenAI

from agentscope.message import ToolCallBlock
from agentscope.state import AgentState
from agentscope.tool import FunctionTool, Toolkit

load_dotenv(override=True)

MODEL_NAME = os.getenv("OPENAI_MODEL", "")
SYSTEM_PROMPT = "你叫 LH，需要用工具获取信息时必须调用工具。"


# ---------------------------------------------------------------------------
# 工具的真实实现
# ---------------------------------------------------------------------------
def get_current_time() -> str:
    now = datetime.now()
    return now.strftime("%Y-%m-%d %H:%M:%S")


def count_text(text: str) -> str:
    """统计一段文本的字符数。

    Args:
        text: 需要统计的文本内容。
    """
    return f"总字符数 {len(text)}，内容是「{text}」"


def read_config() -> str:
    """读取 config.yaml 的内容。"""
    raise FileNotFoundError("配置文件 config.yaml 不存在")


# 手写循环用的登记表：名字 -> 函数
REGISTRY = {"get_current_time": get_current_time, "count_text": count_text, "read_config": read_config}

# 框架用的登记处
TOOLKIT = Toolkit(
    tools=[
        FunctionTool(count_text, is_read_only=True),
        FunctionTool(read_config, is_read_only=True),
    ],
)


def schema(name: str, description: str) -> dict:
    """手写循环没有 FunctionTool，工具说明书只能自己写。"""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    }


TOOLS_TIME = [schema("get_current_time", "获取当前的日期和时间。用户问时间、日期、星期时必须调用。")]
TOOLS_CONFIG = [schema("read_config", "读取 config.yaml 文件的内容。用户问配置文件里写了什么时必须调用。")]


# ---------------------------------------------------------------------------
# 一、三种坏掉的调用：手写 vs 框架
# ---------------------------------------------------------------------------
def handwritten(name: str, arguments: str) -> str:
    """手写循环里执行一次工具调用。这里故意不加 try，看最坏情况。"""
    if name not in REGISTRY:  # 教程 bare_loop.py 的写法：编出来的工具名先拦下来
        raise LookupError(f"没有名为 {name} 的工具。可用工具：{', '.join(REGISTRY)}")
    args = json.loads(arguments)
    return str(REGISTRY[name](**args))


async def framework(name: str, arguments: str) -> tuple[str, str]:
    """交给框架的 Toolkit 执行同一次调用。它总会回一条结果，不往外抛异常。"""
    call = ToolCallBlock(id="call_1", name=name, input=arguments)
    final = None
    async for chunk in TOOLKIT.call_tool(call, AgentState()):
        final = chunk
    state = getattr(final.state, "value", final.state)
    text = " ".join(getattr(block, "text", "") for block in final.content)
    return str(state), text


async def part_one() -> None:
    print("=" * 66)
    print("一、三种坏掉的调用：手写循环 vs 框架（不耗 key）")
    print("=" * 66)
    cases = [
        ("坏法 1  模型给的参数是半截 JSON", "count_text", '{"text": "手写循环其实不复杂。}'),
        ("坏法 2  模型编了一个不存在的工具名", "read_file", "{}"),
        ("坏法 3  工具自己炸了", "read_config", "{}"),
    ]
    for label, name, arguments in cases:
        print()
        print(label)
        print(f"  调用 {name}，参数 {arguments}")
        try:
            result = handwritten(name, arguments)
            print(f"  手写循环：{result!r}")
        except Exception as exc:  # noqa: BLE001
            print(f"  手写循环：炸了 -> {type(exc).__name__}: {exc}")
            print("            没有 try 接的话，整个程序到这里就退出了")
        state, text = await framework(name, arguments)
        print(f"  框架    ：没炸，回了一条状态为 {state} 的结果 -> {text!r}")

    print()
    print("坏法 1 值得多看一眼：手写循环里 json.loads 直接炸，框架却没报错。")
    print("  因为框架解析参数用的是「尽力修复」（源码里叫 _json_loads_with_repair）。")
    print("  是好事还是坏事？模型话没说完，工具却拿着修出来的参数照常干了。")


# ---------------------------------------------------------------------------
# 二、把历史存错，看 API 怎么骂
# ---------------------------------------------------------------------------
def build_client() -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key=os.getenv("OPENAI_API_KEY", ""),
        base_url=os.getenv("OPENAI_BASE_URL", "") or None,
    )


def error_text(exc: Exception) -> str:
    """从 API 的报错里把真正的那句话抠出来。"""
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
    return str(exc)


async def call_model(client: AsyncOpenAI, messages: list, tools: list):
    return await client.chat.completions.create(model=MODEL_NAME, messages=messages, tools=tools)


async def try_request(client: AsyncOpenAI, label: str, messages: list, tools: list) -> None:
    print()
    print(f"  {label}")
    try:
        resp = await call_model(client, messages, tools)
    except Exception as exc:  # noqa: BLE001
        print(f"    API 报错（HTTP {getattr(exc, 'status_code', '?')}）：{error_text(exc)[:300]}")
        return
    print(f"    正常返回：{resp.choices[0].message.content!r}")


async def part_two(client: AsyncOpenAI) -> None:
    print()
    print("=" * 66)
    print("二、把历史存错，看 API 怎么骂（要 key）")
    print("=" * 66)
    base = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "现在几点？"},
    ]
    print("先正常问一次，拿到模型真实发出的工具调用：")
    resp = await call_model(client, base, TOOLS_TIME)
    message = resp.choices[0].message
    tool_calls = message.tool_calls or []
    if not tool_calls:
        print("  模型这次没调工具，直接答了。再跑一次试试。")
        return
    first = tool_calls[0]
    print(f"  它要调 {first.function.name}，这次调用的编号是 {first.id}")

    # 存对了的样子（照教程 bare_loop.py）：assistant 消息带着 tool_calls 存回去
    done = {"role": "assistant", "content": message.content, "tool_calls": [first.model_dump()]}
    # 工具结果带着同一个编号回填
    result = {"role": "tool", "tool_call_id": first.id, "content": get_current_time()}

    await try_request(client, "写对了：assistant 消息带着 tool_calls 存回去，结果用同一个编号回填", base + [done, result], TOOLS_TIME)
    await try_request(client, "写错 1：漏存那条 assistant 消息，只把工具结果塞回去", base + [result], TOOLS_TIME)
    await try_request(
        client,
        "写错 2：assistant 存了，但结果的 tool_call_id 是随便编的",
        base + [done, {**result, "tool_call_id": "call_随便编的"}],
        TOOLS_TIME,
    )


# ---------------------------------------------------------------------------
# 三、工具炸了，把错误回给模型
# ---------------------------------------------------------------------------
async def part_three(client: AsyncOpenAI) -> None:
    print()
    print("=" * 66)
    print("三、工具炸了，接住以后回给模型，看它能不能自己想办法（要 key）")
    print("=" * 66)
    question = "config.yaml 里的数据库地址是什么？"
    print(f"[你] {question}")
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    for i in range(1, 4):  # 最多转 3 圈
        resp = await call_model(client, messages, TOOLS_CONFIG)
        message = resp.choices[0].message
        tool_calls = message.tool_calls or []
        print(f"  [第 {i} 轮] 模型返回 tool_calls={len(tool_calls)}")

        if not tool_calls:  # 不要工具了 = 它准备直接回答
            print(f"  它最后说的话：{message.content!r}")
            return

        messages.append(
            {"role": "assistant", "content": message.content, "tool_calls": [tc.model_dump() for tc in tool_calls]},
        )
        for tc in tool_calls:
            try:
                name = tc.function.name
                if name not in REGISTRY:
                    raise LookupError(f"没有名为 {name} 的工具。可用工具：{', '.join(REGISTRY)}")
                args = json.loads(tc.function.arguments or "{}")  # 解析参数也在 try 里
                print(f"           -> 调用 {name}({args})")
                result = REGISTRY[name](**args)
            except Exception as exc:  # noqa: BLE001  工具炸了只影响这一条结果
                result = f"工具执行失败：{exc}"
            print(f"           <- 回填给模型：{result}")
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": str(result)})

    print("  （转满 3 圈还没停）")


async def main() -> None:
    await part_one()
    client = build_client()
    await part_two(client)
    await part_three(client)


if __name__ == "__main__":
    asyncio.run(main())
