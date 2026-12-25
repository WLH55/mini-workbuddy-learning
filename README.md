# mini-workbuddy 学习仓库

跟 Datawhale 的 [mini-workbuddy](https://github.com/datawhalechina/mini-workbuddy) 教程，用 AgentScope 2.x 从零搭一个本地智能体工作台。这里放我每章的学习笔记和自己跑的实验。

## 课程资料来源

- 教程仓库：<https://github.com/datawhalechina/mini-workbuddy>
- 图文教程：<https://datawhalechina.github.io/mini-workbuddy/>
- AgentScope 文档：<https://docs.agentscope.io/zh/versions/2.0.11>

笔记里引用的教程内容版权归原作者（Datawhale）所有，我的笔记是个人学习记录。

## 进度

| 章节 | 笔记 | 状态 |
|---|---|---|
| 第 1 章 我们究竟要造什么 | [ch01](notes/ch01-我们究竟要造什么.md) | 已完成 |
| 第 2 章 读懂一次对话 | [ch02](notes/ch02-读懂一次对话.md) | 已完成 |
| 第 3 章 给它一双手 | [ch03](notes/ch03-给它一双手.md) | 已完成 |
| 第 4 章 解剖 ReAct 循环 | [ch04](notes/ch04-解剖ReAct循环.md) | 已完成 |
| 第 5 章 装进一个工作区 | [ch05](notes/ch05-装进一个工作区.md) | 已完成 |
| 第 6 章 工具不够用就自己造 | [ch06](notes/ch06-工具不够用就自己造.md) | 已完成 |
| 第 7 章 别让它乱删东西 | [ch07](notes/ch07-别让它乱删东西.md) | 已完成 |
| 第 8 章 别乱猜，先问一句 | [ch08](notes/ch08-别乱猜先问一句.md) | 已完成 |
| 第 9 章 会话要活下去 | [ch09](notes/ch09-会话要活下去.md) | 已完成 |

## 目录

- `notes/` 每章笔记：我自己的理解，加上动手试了什么
- `practice/` 我自己写的实验脚本，按章节归档，每个文件夹里的 README 写了怎么跑：
  - `practice/ch01/` 第 1 章：实验「记忆存在哪」（while 循环，可以边聊边看记忆变化）
  - `practice/ch02/` 第 2 章：实验「三个模型的事件流对比」「reasoner 的思考丢在哪」
  - `practice/ch03/` 第 3 章：实验「没工具 vs 有工具」「带工具的聊天」
  - `practice/ch04/` 第 4 章：实验「把循环弄坏」「撞 max_iters」「并发还是排队」「转满 max_iters 时历史长什么样」
  - `practice/ch05/` 第 5 章：实验「认识工作区」「只读聊天」「环境说明的 A/B 对比」「先读后写」
  - `practice/ch06/` 第 6 章：实验「自定义工具的五个坑」「造两个工具来聊天」
  - `practice/ch07/` 第 7 章：实验「权限模式矩阵与 PowerShell 实测」「人在环暂停/续跑与三个坑」「带确认循环的工作区聊天」
  - `practice/ch08/` 第 8 章：实验「`structured_schema` 底层机制验证」「两道关 + 默认权限闸机聊天」
  - `practice/ch09/` 第 9 章：`JsonStateStore` 与实验「`AgentState` 落盘与恢复」「`reply_context` 清不清的正反对照」「持久化工作台聊天」

## 环境

Python 3.12/3.13 + agentscope 2.0.13。支持 OpenAI 兼容接口（`OpenAIChatModel`）或原生 Gemini 接口（`GeminiChatModel` + `google-genai`，第 7–9 章实测使用 `gemini-3.5-flash-lite`），配置放 `.env`（不入库）。
