# mini-workbuddy 学习仓库

Datawhale 组队学习 [mini-workbuddy](https://github.com/datawhalechina/mini-workbuddy) 的个人学习仓库：跟着教程用 **AgentScope 2.x** 从零搭一个本地智能体工作台。

## 课程资料来源（尊重作者权益）

- 开源仓库：<https://github.com/datawhalechina/mini-workbuddy>
- 图文教程：<https://datawhalechina.github.io/mini-workbuddy/>
- 打卡入口：<https://teamlearning.datawhale.cn/topics/1>

本仓库所有笔记均为个人学习心得与运行记录，教程原文版权属于 Datawhale 及原作者，引用处均已标注出处。

## 学习进度

| Task | 章节 | 状态 | 笔记 |
|---|---|---|---|
| Task01 | 第 1 章 我们究竟要造什么 | ✅ 已完成 | [notes/ch01-我们究竟要造什么.md](notes/ch01-我们究竟要造什么.md) |
| Task01 | 第 2 章 读懂一次对话（Msg / Block / Event） | ✅ 已完成 | [notes/ch02-读懂一次对话.md](notes/ch02-读懂一次对话.md) |

## 目录结构

```text
├── README.md          # 本文件：学习进度总览
├── notes/             # 各章学习笔记（心得 + 归纳 + 运行记录）
│   ├── ch01-我们究竟要造什么.md
│   └── ch02-读懂一次对话.md
├── practice/          # 自己动手跑出来的运行记录
└── tutorial/          # 教程官方仓库的本地克隆（仅本地参考，不纳入版本管理）
```

## 环境说明

- Python 3.13.3 / agentscope 2.x
- 模型接入走 OpenAI 兼容接口，配置全部放 `.env`（不入库）：
  `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`
