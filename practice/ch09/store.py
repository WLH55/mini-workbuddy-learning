"""第 9 章：会话状态持久化存储层 JsonStateStore。

文件系统 + JSON，不依赖 Redis 或数据库。
三个键定位一条会话：user_id / agent_id / session_id。

目录结构：
    .sessions/<user_id>/<agent_id>/<session_id>.json       完整 AgentState
    .sessions/<user_id>/<agent_id>/<session_id>.meta.json  会话列表用的元信息
"""

import json
import os
import time
from typing import Any

from agentscope.state import AgentState


class JsonStateStore:
    """把 AgentState 存成 JSON 文件。load() 原样读回，不清 reply_context 或 tool_context。"""

    def __init__(self, root: str = ".sessions") -> None:
        self.root = root

    def _dir(self, user_id: str, agent_id: str) -> str:
        return os.path.join(self.root, user_id, agent_id)

    def _path(self, user_id: str, agent_id: str, session_id: str, meta: bool = False) -> str:
        suffix = ".meta.json" if meta else ".json"
        return os.path.join(self._dir(user_id, agent_id), f"{session_id}{suffix}")

    def save(
        self,
        user_id: str,
        agent_id: str,
        state: AgentState,
        title: str = "",
    ) -> None:
        directory = self._dir(user_id, agent_id)
        os.makedirs(directory, exist_ok=True)

        with open(self._path(user_id, agent_id, state.session_id), "w", encoding="utf-8") as f:
            f.write(state.model_dump_json(indent=2))

        meta = {
            "session_id": state.session_id,
            "title": title or self._guess_title(state),
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "message_count": len(state.context),
            "task_count": len(state.tasks_context.tasks),
            "summary_len": len(state.summary or ""),
        }
        with open(self._path(user_id, agent_id, state.session_id, meta=True), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

    def load(self, user_id: str, agent_id: str, session_id: str) -> AgentState | None:
        path = self._path(user_id, agent_id, session_id)
        if not os.path.exists(path):
            return None

        with open(path, encoding="utf-8") as f:
            return AgentState.model_validate_json(f.read())

    def list_sessions(self, user_id: str, agent_id: str) -> list[dict[str, Any]]:
        directory = self._dir(user_id, agent_id)
        if not os.path.isdir(directory):
            return []

        sessions: list[dict[str, Any]] = []
        for name in os.listdir(directory):
            if not name.endswith(".meta.json"):
                continue
            with open(os.path.join(directory, name), encoding="utf-8") as f:
                sessions.append(json.load(f))
        sessions.sort(key=lambda m: m["updated_at"], reverse=True)
        return sessions

    def delete(self, user_id: str, agent_id: str, session_id: str) -> bool:
        removed = False
        for meta in (False, True):
            path = self._path(user_id, agent_id, session_id, meta=meta)
            if os.path.exists(path):
                os.remove(path)
                removed = True
        return removed

    @staticmethod
    def _guess_title(state: AgentState, limit: int = 24) -> str:
        """拿第一条用户消息当标题。"""
        for msg in state.context:
            if getattr(msg, "role", "") == "user":
                text = (msg.get_text_content() or "").strip().replace("\n", " ")
                if text:
                    return text[:limit]
        return "新会话"
