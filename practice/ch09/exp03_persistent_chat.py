"""我的小实验：串联第 7、8、9 章——能记住对话、任务和权限规则的持久工作台

功能：
  - 工作区：practice/ch09/sandbox/（不会在启动时清空，保留你的操作结果）
  - 任务工具：TaskCreate / TaskList / TaskUpdate（任务跟着 AgentState 一起持久化）
  - 权限控制：默认 DEFAULT，手写确认循环（允许/拒绝/始终允许），规则也跟着 state 落盘
  - 状态存储：JsonStateStore，存在 practice/ch09/.sessions/
    每轮对话结束、以及遇到 REQUIRE_USER_CONFIRM 暂停时，都会立即落盘。

命令：
  /sessions   列出已保存的会话
  /tasks      查看当前会话的任务
  /rules      查看当前会话的权限模式与规则
  /new        开一个新会话
  /exit       退出

运行：python practice/ch09/exp03_persistent_chat.py [session_id]
"""

import asyncio
import json
import os
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import GeminiCredential, OpenAICredential
from agentscope.event import ConfirmResult, EventType, UserConfirmResultEvent
from agentscope.message import UserMsg
from agentscope.model import GeminiChatModel, OpenAIChatModel
from agentscope.permission import (
    PermissionBehavior,
    PermissionMode,
    PermissionRule,
)
from agentscope.state import AgentState
from agentscope.tool import TaskCreate, TaskList, TaskUpdate, Toolkit
from agentscope.workspace import LocalWorkspace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from store import JsonStateStore  # noqa: E402

load_dotenv(override=True)

SANDBOX = HERE / "sandbox"
STORE_ROOT = HERE / ".sessions"
USER_ID = "lathan"
AGENT_ID = "lh"
EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "q"}


def build_model():
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    if gemini_key:
        return GeminiChatModel(
            credential=GeminiCredential(api_key=gemini_key),
            model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            context_size=32_768,
        )
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "") or None,
        ),
        model=os.getenv("OPENAI_MODEL", ""),
        context_size=32_768,
    )


async def build_agent(workspace: LocalWorkspace, state: AgentState | None) -> Agent:
    tools = await workspace.list_tools()
    instructions = await workspace.get_instructions()
    agent = Agent(
        name="lathan",
        system_prompt="你叫 LH，是一个可靠的文件与任务助手。回答简短。\n\n" + instructions,
        model=build_model(),
        toolkit=Toolkit(tools=[*tools, TaskCreate(), TaskList(), TaskUpdate()]),
        offloader=workspace,
        state=state,
        react_config=ReActConfig(max_iters=8),
    )
    return agent


def print_sessions(store: JsonStateStore) -> None:
    sessions = store.list_sessions(USER_ID, AGENT_ID)
    if not sessions:
        print("（还没有已保存的会话）")
        return
    print("会话列表：")
    for m in sessions:
        print(
            f"  {m['session_id'][:12]}…  {m['updated_at']}  "
            f"消息 {m['message_count']:<3} 任务 {m['task_count']:<2}  {m['title']}"
        )


def print_tasks(agent: Agent) -> None:
    tasks = agent.state.tasks_context.tasks
    if not tasks:
        print("（当前会话没有任务）")
        return
    for t in tasks:
        print(f"  - [{getattr(t, 'status', '?')}] {t.subject}：{t.description}")


def print_rules(agent: Agent) -> None:
    ctx = agent.state.permission_context
    print(f"当前权限模式：{ctx.mode.value}")
    for label, bucket in (("allow", ctx.allow_rules), ("ask", ctx.ask_rules), ("deny", ctx.deny_rules)):
        items = [(name, r) for name, lst in bucket.items() for r in lst]
        if not items:
            print(f"  {label}_rules: （空）")
            continue
        for name, r in items:
            print(f"  {label}_rules: {name} content={r.rule_content!r} source={r.source}")


async def chat_once(agent: Agent, store: JsonStateStore, text: str) -> None:
    inputs = UserMsg(name="user", content=text)
    while True:
        pending = None
        async for event in agent.reply_stream(inputs):
            if event.type == EventType.REQUIRE_USER_CONFIRM:
                pending = event
                break
            if event.type == EventType.TEXT_BLOCK_DELTA:
                print(getattr(event, "delta", ""), end="", flush=True)
            elif event.type == EventType.TOOL_CALL_START:
                print(f"\n  → {getattr(event, 'tool_call_name', '')}", flush=True)
            elif event.type == EventType.TOOL_RESULT_END:
                print(f"    ← 完成（{getattr(event, 'state', '')}）", flush=True)

        if pending is None:
            print()
            store.save(USER_ID, AGENT_ID, agent.state)
            return

        # 暂停等待确认时也立即落盘，避免进程被强杀丢掉暂停上下文
        store.save(USER_ID, AGENT_ID, agent.state)

        results = []
        for tc in pending.tool_calls:
            try:
                args = json.dumps(json.loads(tc.input), ensure_ascii=False)
            except (TypeError, ValueError):
                args = tc.input
            print(f"\n  ⚠ 需要确认：{tc.name}  参数：{args}")
            ans = input("    允许？[y] 允许 / [n] 拒绝 / [a] 始终允许 > ").strip().lower()
            rules = []
            if ans == "a":
                if tc.name == "PowerShell":
                    print("    [警告] Windows 下 PowerShell 无 bypass_immune 保护！")
                rule = PermissionRule(
                    tool_name=tc.name,
                    rule_content="",
                    behavior=PermissionBehavior.ALLOW,
                    source="user",
                )
                # 只放进 ConfirmResult.rules，框架会自动 add_rule，避免重复写入
                rules.append(rule)
            results.append(ConfirmResult(confirmed=ans in ("y", "a"), tool_call=tc, rules=rules))

        inputs = UserConfirmResultEvent(reply_id=pending.reply_id, confirm_results=results)


async def main() -> None:
    SANDBOX.mkdir(parents=True, exist_ok=True)
    os.chdir(SANDBOX)
    store = JsonStateStore(str(STORE_ROOT))

    session_id = sys.argv[1] if len(sys.argv) > 1 else None
    state = None
    if session_id:
        state = store.load(USER_ID, AGENT_ID, session_id)
        if state is None:
            print(f"会话 {session_id} 不存在，按新会话启动。")
            state = AgentState()
            state.session_id = session_id
            state.permission_context.mode = PermissionMode.DEFAULT
        else:
            print(f"已恢复会话 {session_id}")
            print(f"  历史消息 {len(state.context)} 条 | 任务 {len(state.tasks_context.tasks)} 条 | 权限模式 {state.permission_context.mode.value}")

    async with LocalWorkspace(workdir=str(SANDBOX)) as workspace:
        agent = await build_agent(workspace, state)
        if state is None:
            agent.state.permission_context.mode = PermissionMode.DEFAULT

        print(f"LH 已就位（exp03：持久化工作台）")
        print(f"当前会话 id：{agent.state.session_id}（下次启动带上它即可恢复）")
        print("命令：/sessions | /tasks | /rules | /new | /exit")

        while True:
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
            if text.lower() == "/sessions":
                print_sessions(store)
                continue
            if text.lower() == "/tasks":
                print_tasks(agent)
                continue
            if text.lower() == "/rules":
                print_rules(agent)
                continue
            if text.lower() == "/new":
                agent = await build_agent(workspace, None)
                agent.state.permission_context.mode = PermissionMode.DEFAULT
                print(f"已开新会话：{agent.state.session_id}")
                continue

            try:
                await chat_once(agent, store, text)
            except Exception as exc:  # noqa: BLE001
                print(f"[出错] {type(exc).__name__}: {str(exc)[:300]}")


if __name__ == "__main__":
    asyncio.run(main())
