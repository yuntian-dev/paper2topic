---
name: paper2topic
description: 把 AI 领域英文论文转成小红书/公众号风格的中文选题方案。支持 docx/pdf/md 输入，输出包含选题概述、开头参考、初稿框架、论文依据提取等结构化内容。当用户需要将学术论文转化为科普内容策划、生成选题方案、拆解论文传播点时使用。
allowed-tools: Bash, Read, Write, Edit, Agent, AskUserQuestion, TodoWrite
---

# paper2topic：论文 → 选题方案 Skill

## 用法

- `/paper2topic <file.docx>` — 处理单个论文，输出选题方案到论文同目录
- `/paper2topic <folder/>` — 批量处理文件夹中所有未处理的 docx/pdf
- `/paper2topic <file.docx> <output_dir>` — 指定输出目录

如果用户没给路径，用 AskUserQuestion 问清楚。

## 客户背景

- 客户：阿里巴巴未来生活实验室（AI 业务部门）
- 平台：小红书、公众号
- 目标：将实验室科学家在 AI 顶会发表的英文论文，转成大众能理解的中文选题方案
- 要求：文字有网感，外行人有兴趣读、读得懂

## 流水线（4 步严格串行）

### Step 0：初始化
- 解析 `$1` 得到 `INPUT_PATH`，推导 `SLUG`（文件名去后缀）
- 如果是文件夹：扫描所有 .docx/.pdf 文件，过滤已有 `-选题方案.md` 的，逐个处理
- 创建工作目录 `.paper2topic_runs/<时间戳>_<SLUG>/`
- 创建 TodoWrite 跟踪进度

### Step 1：解析论文
- 调用 `python ~/.claude/skills/paper2topic/scripts/parse_docx.py <INPUT_PATH> <work_dir>`
- 产物：`<work_dir>/parsed.md`
- 如果输入已经是 .md：跳过解析，直接复制到 work_dir

### Step 2：核心信息提取（Agent）
- 输入：`<work_dir>/parsed.md`
- prompt 内容：读取 `~/.claude/skills/paper2topic/prompts/01_extract.md`
- 用 Agent 工具（subagent_type: general-purpose）执行
- Agent 需要：
  1. 读取 parsed.md 全文
  2. 按 prompt 中的 JSON schema 提取信息
  3. 将结果写入 `<work_dir>/extract.json`
- 产物：`<work_dir>/extract.json`

### Step 3：选题方案生成（Agent）
- 输入：`<work_dir>/extract.json` + `~/.claude/skills/paper2topic/examples/reference_topic.md`
- prompt 内容：读取 `~/.claude/skills/paper2topic/prompts/02_topic_writer.md`
- 用 Agent 工具（subagent_type: general-purpose）执行
- Agent 需要：
  1. 读取 extract.json
  2. 读取 reference_topic.md 学习风格
  3. 按 prompt 中的模板生成选题方案
  4. 将结果写入 `<work_dir>/topic_draft.md`
- 产物：`<work_dir>/topic_draft.md`

### Step 4：落盘
- 读取 `<work_dir>/topic_draft.md`
- 输出到目标位置：
  - 默认：论文同目录下 `<SLUG>-选题方案.md`
  - 如果指定了 output_dir：`<output_dir>/<SLUG>-选题方案.md`
- 保留 work_dir 中间产物用于调试

## 批量处理逻辑

当输入是文件夹时：
1. 扫描文件夹中所有 `.docx` 和 `.pdf` 文件
2. 检查每个文件是否已有对应的 `-选题方案.md`（跳过已处理的）
3. 对未处理的文件逐个执行 Step 1-4
4. 每处理完一篇，输出进度提示

## 错误处理
- parse_docx.py 解析失败：尝试 pandoc 作为 fallback
- Agent 输出非合法 JSON：重试一次，仍失败则存档原始输出并报错
- 论文内容过短（< 1000 字）：警告用户可能不是完整论文

## 重要约束
- 所有"智能"步骤都用 Agent 工具，不直接调用外部 API
- 中间 JSON 必须是合法 JSON
- 选题方案必须包含：标题、概述、开头参考、初稿框架、论文依据提取、传播亮点
- 不要过度吹捧技术，客观呈现进展和局限性
