# mini-workbuddy 学习仓库

跟 Datawhale 的 [mini-workbuddy](https://github.com/datawhalechina/mini-workbuddy) 教程，用 AgentScope 2.x 从零搭一个本地智能体工作台。这里放我每章的学习笔记和自己跑的实验。

## 课程资料来源

- 教程仓库：<https://github.com/datawhalechina/mini-workbuddy>
- 图文教程：<https://datawhalechina.github.io/mini-workbuddy/>
- AgentScope 文档：<https://docs.agentscope.io/zh/versions/2.0.11>

笔记里引用的教程内容版权归原作者（Datawhale）所有，我的笔记是个人学习记录。

## 进度

| Task | 章节 | 笔记 |
|---|---|---|
| Task01 | 第 1 章 我们究竟要造什么 | [ch01](notes/ch01-我们究竟要造什么.md) |
| Task01 | 第 2 章 读懂一次对话 | [ch02](notes/ch02-读懂一次对话.md) |

## 目录

- `notes/` 每章笔记：我自己的理解，加上动手试了什么
- `practice/` 我自己写的实验脚本，按章节归档，每个文件夹里的 README 写了怎么跑：
  - `practice/ch01/` 第 1 章：实验「记忆存在哪」（while 循环，可以边聊边看记忆变化）
  - `practice/ch02/` 第 2 章：实验「三个模型的事件流对比」「reasoner 的思考丢在哪」

## 环境

Python 3.13 + agentscope 2.0.13。模型走 OpenAI 兼容接口，配置放 `.env`（不入库）。
