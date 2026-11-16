# CSI201 Coursework I：Networked Quiz Tournament

一个在命令行里玩的多人联网答题游戏：一个 server、多个 client，用 Python 3.12 和原生 TCP socket 写成。
这是我们组 CW1（Part I，占课程总成绩 20%）的仓库，**截止时间是 2026 年 12 月 10 日 23:59**。

> 这个仓库是 private 的。提交之前不要把任何内容公开，也不要发给别的组（Task Sheet 的 Academic Integrity 部分）。

## 目录

- [仓库里有什么](#仓库里有什么)
- [运行前的准备](#运行前的准备)
- [怎么运行](#怎么运行)
- [怎么玩](#怎么玩)
- [怎么跑测试](#怎么跑测试)
- [怎么读这个项目](#怎么读这个项目)
- [还没做完的事](#还没做完的事)
- [不能碰的红线](#不能碰的红线)
- [怎么协作](#怎么协作)
- [常见问题](#常见问题)

## 仓库里有什么

| 路径 | 内容 | 会不会提交 |
|---|---|---|
| `Codes/` | 全部代码、题库、测试，还有一份英文 `README.md` | 会，这是 ZIP 里的 `Codes` |
| `Documentation/` | 开发文档草稿 `Development_Documentation_DRAFT.md`（占 60 分的那份） | 会，补完后导出成 PDF |
| `CSI201_CW1_Docker_Env/` | 老师发的官方 Docker 环境：`Dockerfile`、`compose.yaml`、`questions_50.json` | 不会 |
| `Tasksheet/Coursework I Task Sheet.pdf` | 任务书，一切以它为准 | 不会 |
| `Tasksheet/CAN201_..._Protocol.pdf` | 老师给的协议参考附录 | 不会 |
| `Lab/`、`Lec/` | 课件原件，代码里用的方法都出自这里。**不在 GitHub 上**（已被 `.gitignore` 忽略），需要的话自己放到本地同名文件夹里 | 不会 |
| `设计说明.md` | 每个设计决定的依据（对应任务书、附录或 Lab 的哪一处） | 不会 |
| `test/` | 一次完整测试的运行记录 | 不会 |

`Codes/` 里的文件：

| 文件 | 作用 |
|---|---|
| `server.py` | 服务器：校验题库、管理房间、计时、算分 |
| `client.py` | 命令行客户端 |
| `protocol.py` | server 和 client 共用的应用层协议（怎么把一条消息装成字节、怎么拆出来） |
| `question_bank.py` | 读取并校验题库，只有 server 用 |
| `questions.json` | 我们自己的题库（2 个 quiz，每个 6 题） |
| `tests/` | 57 个自动测试 |

## 运行前的准备

1. 安装并**打开** Docker Desktop。
2. 把仓库 clone 到本地。
3. 不需要安装 Python，也不需要装任何包，程序都在 Docker 里跑。

## 怎么运行

**重要：`Codes/` 里故意没有 `Dockerfile` 和 `compose.yaml`。** 任务书规定提交的 ZIP 里不能有它们，为了防止最后忘记删，干脆不放进去。所以所有命令都要在官方环境文件夹 `CSI201_CW1_Docker_Env/` 里执行，并用 `-v ../Codes:/code` 告诉 Docker 代码在哪。

### 第 1 步：构建环境（只需要做一次）

打开终端，进入官方环境文件夹：

    cd CSI201_CW1_Docker_Env
    docker compose build

### 第 2 步：启动 server（终端 1）

    cd CSI201_CW1_Docker_Env
    docker compose run --rm -v ../Codes:/code --name csi201-server python server.py --host 0.0.0.0 --port 5000 --questions questions.json

看到 `SERVER_READY` 就说明启动成功。这个终端不要关。

### 第 3 步：启动 client（每个玩家开一个新终端）

    cd CSI201_CW1_Docker_Env
    docker compose run --rm -v ../Codes:/code python client.py --server csi201-server --port 5000 --id 1001 --name Alice

再开一个终端，换一个 `--id` 和 `--name`：

    cd CSI201_CW1_Docker_Env
    docker compose run --rm -v ../Codes:/code python client.py --server csi201-server --port 5000 --id 1002 --name Bob

### 第 4 步：结束

- client 里输入 `/quit`。
- server 的终端按 `Ctrl+C`。

### 命令里每一段是什么意思

| 片段 | 意思 |
|---|---|
| `docker compose run --rm` | 用官方环境启动一个容器，结束后自动删除 |
| `-v ../Codes:/code` | 把我们的 `Codes` 文件夹放进容器的 `/code`（程序在那里运行） |
| `--name csi201-server` | 给 server 容器起个名字，client 用这个名字找到它 |
| `python` | compose 里的服务名，同时会用 Python 运行后面的文件 |
| `--host 0.0.0.0` | server 监听容器的所有网络接口（Lab 4 讲过） |
| `--port 5000` | 端口，可以换成别的，server 和 client 要一致 |
| `--questions questions.json` | 题库文件。想用老师给的 50 题测试，见下面的常见问题 |

## 怎么玩

client 登录后输入命令（输入 `/help` 可以随时看列表）：

| 命令 | 作用 |
|---|---|
| `/quizzes` | 看有哪些 quiz |
| `/create <quiz_id>` | 用某个 quiz 建房间，你成为 host |
| `/rooms` | 看可以加入的房间 |
| `/join <room_code>` | 加入房间 |
| `/players` | 看房间里的人和准备状态 |
| `/ready`、`/unready` | 准备 / 取消准备 |
| `/start` | host 开始比赛（所有人都 ready 才行） |
| `A` / `B` / `C` / `D` | 回答当前题目（也可以写 `/answer A`） |
| `/score` | 看当前排行榜 |
| `/leave` | 离开房间 |
| `/quit` | 退出 |

一局完整的流程：

1. Alice：`/quizzes`，然后 `/create transport-layer`，屏幕会显示房间号（比如 1001）。
2. Bob：`/rooms`，然后 `/join 1001`。
3. 两人都输入 `/ready`。
4. Alice：`/start`。
5. 每道题出现后输入 A、B、C 或 D。时间到或所有人都答完，就公布答案和分数。
6. 最后一题结束后显示最终排行榜。

游戏规则（比如谁能开始、host 离开会怎样、迟到的答案怎么处理）写在 `Codes/README.md` 的 "Rules and assumptions"。

## 怎么跑测试

    cd CSI201_CW1_Docker_Env
    docker compose run --rm -v ../Codes:/code python -m unittest discover -s tests -v

大约需要 45 秒，最后一行是 `OK` 就是全部通过（应该是 57 个测试）。**改了代码之后一定要重新跑一遍。**

## 怎么读这个项目

每个人都要能讲清楚整个项目（任务书写明会用视频和面谈检查），建议按这个顺序读：

1. `Tasksheet/Coursework I Task Sheet.pdf`：先知道要求是什么。
2. `设计说明.md`：每个设计决定为什么这么做，出自哪份课件。
3. `Codes/protocol.py`：最短，先看懂"一条消息 = 4 字节长度 + JSON"（Lab 5 的 framing）。
4. `Codes/question_bank.py`：题库校验，对照任务书里的 schema 表看。
5. `Codes/server.py`：先读文件开头的注释（三种线程、一把锁），再按 "accept 循环 → client 线程 → request handlers → quiz 线程" 的顺序读。
6. `Codes/client.py`：两个线程，一个收消息，一个读键盘输入。
7. `Codes/tests/`：每个测试的名字就说明了它在检查什么。
8. `Documentation/Development_Documentation_DRAFT.md`：文档草稿，协议的完整定义在第 6 节。

## 还没做完的事

这些必须由我们自己完成，不能让 AI 代做（任务书禁止用 AI 生成图片、图表和截图）：

- [ ] 文档草稿里所有 `[FIGURE ...]`：用普通画图工具自己画（架构图、状态图、时序图）。
- [ ] 文档草稿里所有 `[EVIDENCE ...]`：自己在 Docker 里运行并截图。
- [ ] 文档草稿里所有 `[TEAM: ...]`：成员信息、分工、贡献百分比（加起来 100%）、缺陷记录、实测数据、参考文献（含所用 AI 工具）。
- [ ] 把文档导出成 `Development_Documentation.pdf`（A4、11pt、单栏、有页码，建议 12 到 18 页）。
- [ ] 录 10 分钟以内的视频，演示 Task 1 到 5，每个人都要讲一部分。
- [ ] 打包：见 `设计说明.md` 第 6 节。

## 不能碰的红线

来自任务书，碰了直接 0 分或违规：

- **不能有任何图形界面**（窗口、网页都不行），否则 Part I 整体 0 分。
- **只能用 Python 3.12 标准库**，不能 `pip install` 任何东西。
- **网络部分只能直接用 `socket`**，不能用 `socketserver`、`asyncio` 的 server API、Flask 等框架。
- **只有 server 能读 `questions.json`**；题目关闭前不能把正确答案发给 client。
- 提交的 ZIP 里不能有 `Dockerfile`、虚拟环境、IDE 文件夹。
- 文档里的图和截图不能用 AI 生成；测试结果必须是真实运行得到的。

改代码时请保持现在的风格：只用课上（Lecture 和 Lab）教过的方法，写得清楚简单。

## 怎么协作

- 改之前先 `git pull`，改完跑一遍测试再 `git push`。
- 每次 commit 写清楚改了什么。任务书说贡献比例可能会用 repository history 核对，所以每个人都要用自己的账号提交自己的工作。
- 如果改了游戏规则或协议，要同时改三处：代码、`Codes/README.md`、文档草稿的第 4 和第 6 节。

## 常见问题

**运行时报 `can't open file '/code/server.py'`**
你不在 `CSI201_CW1_Docker_Env` 文件夹里，或者漏了 `-v ../Codes:/code`。

**client 连不上，报 `cannot connect`**
先确认 server 终端已经显示 `SERVER_READY`，并且 server 命令里有 `--name csi201-server`，两边端口一致。

**报 `container name "csi201-server" is already in use`**
上一个 server 还在运行。到它的终端按 `Ctrl+C`，或者执行 `docker rm -f csi201-server`。

**`docker compose build` 很慢或失败**
确认 Docker Desktop 已经打开，网络正常。

**想用老师给的 50 题题库测试**
把 `CSI201_CW1_Docker_Env/questions_50.json` 复制一份到 `Codes/`，启动 server 时把 `--questions` 换成 `questions_50.json`。测试完把这份副本删掉，不要提交。

**登录时报 `DUPLICATE_USER` 或 `DUPLICATE_NAME`**
这个 ID 或名字已经有人在用，换一个。

**题库有问题时 server 会怎样**
打印 `ERROR: invalid question bank: ...`（会指出是哪一处不合法），然后直接退出，不会监听端口。
