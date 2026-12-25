"""我的小实验：AgentState 落盘与恢复，到底哪些东西能活下来？

对应第 9 章 9.0 ~ 9.2。不调模型，不需要 key。

三段输出：
  一、同一进程里两个 AgentState 各记各的，互不干扰
  二、把消息、任务、第 7 章权限模式与规则、工具分组一起存盘，看磁盘文件形状与字节数
  三、del 掉内存对象后读回，验证这四样东西全部活下来，且恢复的权限规则真的继续生效

运行：python practice/ch09/exp01_state_persistence.py
"""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from agentscope.message import UserMsg
from agentscope.permission import (
    PermissionBehavior,
    PermissionEngine,
    PermissionMode,
    PermissionRule,
)
from agentscope.state import AgentState
from agentscope.tool import TaskCreate, Write

from store import JsonStateStore

USER_ID = "lathan"
AGENT_ID = "lh"
STORE_ROOT = HERE / ".sessions" / "_exp01"


def title(text: str) -> None:
    print()
    print("=" * 72)
    print(text)
    print("=" * 72)


async def main() -> None:
    shutil.rmtree(STORE_ROOT, ignore_errors=True)
    store = JsonStateStore(str(STORE_ROOT))

    try:
        title("一、同一个进程里两个 AgentState，各记各的")
        a, b = AgentState(), AgentState()
        a.context.append(UserMsg(name="user", content="记住：我的周报固定分三段，进度、问题、下周计划。"))
        print(f"  state a：id={a.session_id[:12]}…  消息={len(a.context)} 条")
        print(f"  state b：id={b.session_id[:12]}…  消息={len(b.context)} 条")
        print("  → 有状态的不是 Agent，是 AgentState。")

        title("二、消息 + 任务 + 权限规则 + 工具分组，一起存盘")
        await TaskCreate().call(_agent_state=a, subject="写进度", description="本周完成项")
        await TaskCreate().call(_agent_state=a, subject="写问题", description="阻塞项")

        a.permission_context.mode = PermissionMode.ACCEPT_EDITS
        PermissionEngine(a.permission_context).add_rule(
            PermissionRule(
                tool_name="Write",
                rule_content="src/**",
                behavior=PermissionBehavior.ALLOW,
                source="user",
            ),
        )
        a.tool_context.activated_groups = ["reporting"]

        store.save(USER_ID, AGENT_ID, a)
        for p in sorted(STORE_ROOT.rglob("*")):
            if p.is_file():
                rel = p.relative_to(STORE_ROOT).as_posix()
                print(f"  {rel}  ({p.stat().st_size} B)")
                if p.name.endswith(".meta.json"):
                    meta = json.loads(p.read_text(encoding="utf-8"))
                    print(f"    meta 内容：{json.dumps(meta, ensure_ascii=False)}")

        title("三、del 内存对象再读回，验证四样东西全部活下来")
        sid = a.session_id
        del a
        restored = store.load(USER_ID, AGENT_ID, sid)
        assert restored is not None

        print(f"  session_id 一致：{restored.session_id == sid}")
        print(f"  消息：{len(restored.context)} 条 -> {restored.context[0].get_text_content()!r}")
        print(f"  任务：{[t.subject for t in restored.tasks_context.tasks]}")
        print(f"  工具激活分组：{restored.tool_context.activated_groups}")
        print(
            f"  权限模式：{restored.permission_context.mode.value}  "
            f"Write allow 规则数：{len(restored.permission_context.allow_rules.get('Write', []))}"
        )

        # 用恢复后的权限上下文实测规则是否真的继续生效
        old_cwd = os.getcwd()
        os.chdir(HERE)
        try:
            eng = PermissionEngine(restored.permission_context)
            d_src = await eng.check_permission(Write(), {"file_path": str(HERE / "src" / "a.py"), "content": "x"})
            d_other = await eng.check_permission(Write(), {"file_path": str(HERE.parent / "outside.py"), "content": "x"})
            print(f"  实测恢复后规则：Write src/a.py -> {d_src.behavior.value}  |  Write ../outside.py -> {d_other.behavior.value}")
        finally:
            os.chdir(old_cwd)
    finally:
        shutil.rmtree(STORE_ROOT, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
