"""我的小实验：把自定义工具的坑一个个踩一遍

对应第 6 章 6.6 的四个坑，外加一个我自己踩出来的第五个。不调模型，不需要 key。
每个坑都是故意写错，看框架真实的反应，再对照正确的写法。

  坑 1  check_permissions 的参数只写了 **kwargs
  坑 2  is_read_only 标成 True，你写的权限判定就不生效了
  坑 3  call 忘了写 async
  坑 4  忘了写 super().__init__()
  坑 5  behavior 传了字符串 "deny" 而不是枚举（教程没写这个）

运行：python practice/ch06/exp01_pitfalls.py
"""

import asyncio

from pydantic import BaseModel

from agentscope.message import TextBlock, ToolCallBlock
from agentscope.permission import PermissionBehavior, PermissionContext, PermissionDecision, PermissionEngine
from agentscope.state import AgentState
from agentscope.tool import ToolBase, ToolChunk, Toolkit


class Nothing(BaseModel):
    """没有参数。"""


class Right(ToolBase):
    """写对了的样子。"""

    def __init__(self, read_only: bool = True) -> None:
        super().__init__()
        self.name = "demo"
        self.description = "演示用的工具"
        self.input_schema = Nothing.model_json_schema()
        self.is_read_only = read_only
        self.is_concurrency_safe = True
        self.permission_checks = 0  # check_permissions 被调用过几次

    async def check_permissions(self, *_args, **_kwargs) -> PermissionDecision:
        self.permission_checks += 1
        return PermissionDecision(behavior=PermissionBehavior.DENY, message="这个工具想拒绝")

    async def call(self, **kwargs):
        yield ToolChunk(content=[TextBlock(text="跑完了")], state="success", is_last=True)


class OnlyKwargs(Right):
    """坑 1：只写 **kwargs，接不住框架按位置传进来的两个参数。"""

    def __init__(self) -> None:
        super().__init__(read_only=False)  # 不是只读，才会走到权限判定

    async def check_permissions(self, **_kwargs) -> PermissionDecision:
        return PermissionDecision(behavior=PermissionBehavior.ALLOW, message="放行")


class NotAsync(Right):
    """坑 3：call 少了 async。"""

    def call(self, **kwargs):
        yield ToolChunk(content=[TextBlock(text="跑完了")], state="success", is_last=True)


class NoSuper(Right):
    """坑 4：忘了 super().__init__()。"""

    def __init__(self) -> None:
        self.name = "demo"
        self.description = "演示用的工具"
        self.input_schema = Nothing.model_json_schema()
        self.is_read_only = True
        self.is_concurrency_safe = True
        self.permission_checks = 0


class StringBehavior(Right):
    """坑 5：behavior 传的是字符串。"""

    def __init__(self, behavior) -> None:
        super().__init__(read_only=False)
        self.behavior = behavior

    async def check_permissions(self, *_args, **_kwargs) -> PermissionDecision:
        return PermissionDecision(behavior=self.behavior, message="我的决定")


async def decide(tool: ToolBase) -> str:
    """只问权限引擎一句：这个工具这次能不能跑。不会真的执行工具。"""
    decision = await PermissionEngine(PermissionContext()).check_permission(tool, {})
    return decision.behavior.value


async def run(tool: ToolBase) -> str:
    """绕过权限引擎，直接把工具跑一遍，看它自己出不出错。"""
    call_block = ToolCallBlock(id="c", name=tool.name, input="{}")
    final = None
    async for chunk in Toolkit(tools=[tool]).call_tool(call_block, AgentState()):
        final = chunk
    state = getattr(final.state, "value", final.state)
    return f"[{state}] {''.join(getattr(b, 'text', '') for b in final.content).strip()}"


def title(number: int, text: str) -> None:
    print()
    print("=" * 66)
    print(f"坑 {number}  {text}")
    print("=" * 66)


async def main() -> None:
    title(1, "check_permissions 的参数只写了 **kwargs")
    try:
        print("  引擎的决定：", await decide(OnlyKwargs()))
    except TypeError as exc:
        print(f"  TypeError: {exc}")
    print("  → 框架是按位置传两个参数（这次调用的入参、权限上下文）的，**kwargs 一个都接不住。")
    print(f"  正确写法（*_args, **_kwargs）时引擎的决定：{await decide(Right(read_only=False))}")

    title(2, "is_read_only 标成 True，你写的权限判定就不生效了")
    print("  这个工具的 check_permissions 想返回 DENY。")
    tool = Right(read_only=True)
    decision = await decide(tool)
    print(f"  is_read_only=True  -> 引擎的决定：{decision}，check_permissions 被调用 {tool.permission_checks} 次")
    tool = Right(read_only=False)
    decision = await decide(tool)
    print(f"  is_read_only=False -> 引擎的决定：{decision}，check_permissions 被调用 {tool.permission_checks} 次")
    print("  → 只读工具走快速通道，直接放行。它决定的不是「判定结果」，是「要不要判定」。")

    title(3, "call 忘了写 async")
    print("  错的：", await run(NotAsync()))
    print("  对的：", await run(Right()))
    print("  → 程序没崩，框架把它变成一条 error 结果回给模型。但这个工具等于永远用不了。")

    title(4, "忘了写 super().__init__()")
    tool = NoSuper()
    print("  照样能跑：", await run(tool))
    print(f"  但它身上有中间件链（_middlewares）吗：{hasattr(tool, '_middlewares')}")
    print("  → 现在不报错，以后给它挂日志、超时、审计，都会静默失效。")

    title(5, "behavior 传了字符串 \"deny\"，而不是枚举（教程没写这个）")
    for behavior in (PermissionBehavior.DENY, "deny", PermissionBehavior.ALLOW, "allow"):
        print(f"  工具想返回 {behavior!r:>34} -> 引擎的决定：{await decide(StringBehavior(behavior))}")
    print("  → PermissionDecision 是个 dataclass，构造时不校验类型。传字符串不报错，但也不算数：")
    print("    放行和拒绝都变成了 ask。要传 PermissionBehavior.DENY 这样的枚举。")


if __name__ == "__main__":
    asyncio.run(main())
