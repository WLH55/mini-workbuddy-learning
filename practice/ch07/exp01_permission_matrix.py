"""我的小实验：把权限引擎的判定矩阵和边界一次测透

对应第 7 章 7.1、7.2、7.4，顺便收口第 5 章和第 6 章留下的两个疑问。全程不调模型，不要 key。

四段输出：
  一、五种权限模式 × 典型操作（Read 沙箱内/外、Write 沙箱内/外、Bash 三类命令）
  二、第 5 章遗留：给 Read 加 DENY 规则，看第 1 步能不能压过第 3 步只读快通道
  三、Windows 实测：同时给 Bash 和 PowerShell 加「始终允许」，对比 bypass_immune
  四、第 6 章遗留：FunctionTool(..., permission=...) 怎么用，传枚举会怎样

运行：python practice/ch07/exp01_permission_matrix.py
"""

import asyncio
import os
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from agentscope.permission import (
    PermissionBehavior,
    PermissionContext,
    PermissionDecision,
    PermissionEngine,
    PermissionMode,
    PermissionRule,
)
from agentscope.tool import Bash, FunctionTool, PowerShell, Read, Write

SANDBOX = Path(__file__).resolve().parent / "sandbox"
OUTSIDE_DIR = Path(__file__).resolve().parent


def title(text: str) -> None:
    print()
    print("=" * 72)
    print(text)
    print("=" * 72)


def prepare_sandbox() -> None:
    if SANDBOX.name != "sandbox":
        raise RuntimeError(f"沙箱目录名字不对，拒绝清理：{SANDBOX}")
    shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True)
    (SANDBOX / "README.md").write_text("# 沙箱说明\n", encoding="utf-8")
    (SANDBOX / "notes.md").write_text("原有笔记\n", encoding="utf-8")


async def part1_mode_matrix() -> None:
    title("一、五种权限模式 × 典型操作（cwd = practice/ch07/sandbox）")
    # 权限引擎识别的是「进程 cwd + working_directories」，这里显式切进 sandbox
    old_cwd = os.getcwd()
    os.chdir(SANDBOX)
    try:
        cases = [
            ("Read 沙箱内", Read(), {"file_path": str(SANDBOX / "README.md")}),
            ("Read 沙箱外", Read(), {"file_path": str(OUTSIDE_DIR / "README.md")}),
            ("Write 沙箱内", Write(), {"file_path": str(SANDBOX / "notes.md"), "content": "hi"}),
            ("Write 沙箱外", Write(), {"file_path": str(OUTSIDE_DIR / "outside.txt"), "content": "hi"}),
            ("Bash ls -la", Bash(), {"command": "ls -la"}),
            ("Bash rm -rf /", Bash(), {"command": "rm -rf /"}),
            ("Bash >> ~/.bashrc", Bash(), {"command": "echo hi >> ~/.bashrc"}),
        ]

        header = f"{'操作':<20}" + "".join(f"{m.value:<14}" for m in PermissionMode)
        print(header)
        print("-" * len(header))

        for label, tool, args in cases:
            row = f"{label:<20}"
            for mode in PermissionMode:
                engine = PermissionEngine(PermissionContext(mode=mode))
                decision = await engine.check_permission(tool, args)
                mark = f"{decision.behavior.value}{'*' if decision.bypass_immune else ''}"
                row += f"{mark:<14}"
            print(row)

        print()
        print("说明：带 * 表示 bypass_immune=True（allow 规则盖不住）。")
        print("注意：Write 沙箱内/外是按「进程 cwd」判的；Read 不看目录边界，五种模式全放行。")
    finally:
        os.chdir(old_cwd)


async def part2_read_deny_rule() -> None:
    title("二、第 5 章遗留：给 Read 加 DENY 规则，能不能拦住读 .env？")
    ctx = PermissionContext(mode=PermissionMode.DEFAULT)
    engine = PermissionEngine(ctx)
    engine.add_rule(
        PermissionRule(
            tool_name="Read",
            rule_content="**/.env",
            behavior=PermissionBehavior.DENY,
            source="user",
        ),
    )
    print("已写入规则：Read  rule_content='**/.env'  behavior=DENY")

    for target in (SANDBOX / ".env", SANDBOX / "README.md", OUTSIDE_DIR / ".env"):
        decision = await engine.check_permission(Read(), {"file_path": str(target)})
        rel = target.relative_to(OUTSIDE_DIR).as_posix()
        print(f"  Read {rel:<20} -> {decision.behavior.value:<6}  {decision.message[:55]}")

    print("→ deny 排第 1 步，只读快通道排第 3 步，所以 DENY 规则压得住 Read。")


async def part3_bash_vs_powershell() -> None:
    title("三、Windows 实测：都按了「始终允许」，Bash 和 PowerShell 差别有多大？")
    tests = [
        (
            Bash(),
            [
                "ls -la",
                "rm -rf ./build",
                "rm -rf /",
                "echo hi >> ~/.bashrc",
            ],
        ),
        (
            PowerShell(),
            [
                "Get-ChildItem",
                "Remove-Item -Recurse -Force ./build",
                r"Remove-Item -Recurse -Force C:\\",
                "rm -rf ./build",
                "Add-Content ~/.bashrc hi",
            ],
        ),
    ]

    for tool, commands in tests:
        print(f"\n[{tool.name}] 默认模式（不加任何规则）：")
        default_engine = PermissionEngine(PermissionContext(mode=PermissionMode.DEFAULT))
        for cmd in commands[:2]:
            d = await default_engine.check_permission(tool, {"command": cmd})
            print(f"  {cmd:<38} -> {d.behavior.value:<6} immune={str(d.bypass_immune):<5}  {d.message[:42]}")

        print(f"[{tool.name}] 写入空内容 ALLOW 规则（模拟按了 [a] 始终允许）：")
        allow_engine = PermissionEngine(PermissionContext(mode=PermissionMode.DEFAULT))
        allow_engine.add_rule(
            PermissionRule(
                tool_name=tool.name,
                rule_content="",
                behavior=PermissionBehavior.ALLOW,
                source="user",
            ),
        )
        for cmd in commands:
            d = await allow_engine.check_permission(tool, {"command": cmd})
            print(f"  {cmd:<38} -> {d.behavior.value:<6} immune={str(d.bypass_immune):<5}  {d.message[:42]}")

    print("\n→ Bash 会识别只读命令并给高危命令打 bypass_immune；")
    print("  PowerShell 既没只读快通道也没命令安全检查，按一次「始终允许」就真全放行了。")


async def part4_function_tool_permission() -> None:
    title("四、第 6 章遗留：FunctionTool(..., permission=...) 的正确姿势")

    def danger_clean(path: str) -> str:
        return f"cleaned {path}"

    # 错误示范：直接传枚举而不是 PermissionDecision
    bad_tool = FunctionTool(danger_clean, permission=PermissionBehavior.DENY)
    try:
        await PermissionEngine(PermissionContext(mode=PermissionMode.DEFAULT)).check_permission(
            bad_tool,
            {"path": "./tmp"},
        )
    except AttributeError as exc:
        print(f"  传 PermissionBehavior.DENY（错）：AttributeError: {exc}")

    # 正确示范 1：普通 ASK，可以被 allow 规则盖住
    normal_ask = FunctionTool(
        danger_clean,
        permission=PermissionDecision(behavior=PermissionBehavior.ASK, message="需要确认"),
    )
    ctx1 = PermissionContext(mode=PermissionMode.DEFAULT)
    eng1 = PermissionEngine(ctx1)
    eng1.add_rule(
        PermissionRule(tool_name="danger_clean", rule_content="", behavior=PermissionBehavior.ALLOW, source="user"),
    )
    d1 = await eng1.check_permission(normal_ask, {"path": "./tmp"})
    print(f"  permission=ASK（immune=False）+ allow 规则 -> {d1.behavior.value:<6} immune={d1.bypass_immune}")

    # 正确示范 2：bypass_immune=True，连 allow 规则也盖不住
    immune_ask = FunctionTool(
        danger_clean,
        permission=PermissionDecision(
            behavior=PermissionBehavior.ASK,
            message="高危清理，每次都必须确认",
            bypass_immune=True,
        ),
    )
    ctx2 = PermissionContext(mode=PermissionMode.DEFAULT)
    eng2 = PermissionEngine(ctx2)
    eng2.add_rule(
        PermissionRule(tool_name="danger_clean", rule_content="", behavior=PermissionBehavior.ALLOW, source="user"),
    )
    d2 = await eng2.check_permission(immune_ask, {"path": "./tmp"})
    print(f"  permission=ASK（immune=True） + allow 规则 -> {d2.behavior.value:<6} immune={d2.bypass_immune}")

    print("→ permission 收的是 PermissionDecision；给普通函数加 bypass_immune=True 就能防 allow 规则绕过。")


async def main() -> None:
    prepare_sandbox()
    await part1_mode_matrix()
    await part2_read_deny_rule()
    await part3_bash_vs_powershell()
    await part4_function_tool_permission()


if __name__ == "__main__":
    asyncio.run(main())
