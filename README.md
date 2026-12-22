# claude-upload-skill

一个 Claude Code 技能：在对话里输入 `/upload`，把**当前这一次对话**（和对话里做出来的文件）上传到你自己的 GitHub 私有仓库。

A Claude Code skill: type `/upload` to push the **current conversation** (plus the files made in it) to your own private GitHub repo, as readable Markdown with an index page.

## 为什么做这个

现有的同步工具大多是把所有对话全量同步上去。这个技能只做一件事：你觉得这次对话重要，打一个斜杠，它就传上去；不打就不传。

- **挑着传**：只上传你执行 `/upload` 的那一次对话。
- **能直接看**：对话整理成 `conversation.md`，仓库首页自动生成目录。
- **覆盖更新**：同一个对话再传一次会替换旧版，旧版留在 git 历史里。
- **带上文件**：对话里创建或修改的文件可以一起上传。

## 安装

需要：Claude Code、git、Python 3。推荐装 [GitHub CLI](https://cli.github.com/)（`gh`）并登录，这样不用另外配置 git 凭证，也能自动新建仓库。

把本仓库里的 `upload` 文件夹复制到 Claude 的技能目录：

```bash
git clone https://github.com/yuanshengbo8-sketch/claude-upload-skill.git
mkdir -p ~/.claude/skills
cp -r claude-upload-skill/upload ~/.claude/skills/
```

Windows（PowerShell）：

```powershell
git clone https://github.com/yuanshengbo8-sketch/claude-upload-skill.git
Copy-Item -Recurse claude-upload-skill\upload "$HOME\.claude\skills\"
```

然后新开一个 Claude 对话。

## 用法

| 输入 | 效果 |
|---|---|
| `/upload` | 上传当前对话，连同对话里做出来的文件 |
| `/upload 定价方案的讨论` | 后面的文字作为备注，写进文档和目录 |
| `/upload src/app.py docs/` | 点名要一起上传的文件或文件夹 |

第一次使用时，Claude 会问你传到哪个仓库：让它新建一个私有仓库，或填一个已有的 `用户名/仓库名`。只问这一次。

也可以不通过 Claude，直接运行脚本：

```bash
python3 ~/.claude/skills/upload/upload.py --set-repo 用户名/仓库名 --create
python3 ~/.claude/skills/upload/upload.py --session <对话ID> --note "备注" --files a.txt
python3 ~/.claude/skills/upload/upload.py --status
```

## 上传后仓库里的样子

```
README.md                      所有对话的目录
conversations/
  2026-12-22_a1b2c3d4/         一个对话一个文件夹（日期 + 对话 ID 前 8 位）
    conversation.md            整理好的可读版本
    transcript.jsonl           原始记录（可用 --no-raw 关掉）
    meta.json
    files/                     一起上传的文件
```

## 安全

- **公开仓库会被拒绝**：目标仓库是公开的时脚本直接报错，除非显式加 `--allow-public`。
- **密钥类文件自动跳过**：`.env`、名字含 `token` / `credential` 的文件、私钥（`id_rsa`、`.pem`、`.key`）等不会作为附加文件上传。
- **对话内容本身不会被过滤**：如果你在对话里贴过密码或密钥，它们会出现在上传的记录里。原始 `transcript.jsonl` 还包含账号邮箱等信息。请务必使用私有仓库。
- 单个文件超过 95MB 会跳过（GitHub 上限是 100MB）。

## 已知限制

- 目前只在 Windows 上实际测试过；macOS / Linux 按相同逻辑编写，但未经实测。
- 只管 Claude Code 的对话，不管其他工具。
- 本地删除的附加文件不会从仓库里删除。
- 没有多台电脑之间的冲突合并；需要全量、双向同步请看 [claude-code-sync](https://github.com/perfectra1n/claude-code-sync)。

## 工作原理

Claude Code 把每个对话存成 `~/.claude/projects/<项目>/<对话ID>.jsonl`。脚本用环境变量 `CLAUDE_CODE_SESSION_ID` 找到当前对话的文件，转成 Markdown，复制到本地的仓库副本（`~/.claude/upload-repo`），然后 `git commit` 和 `git push`。只用 Python 标准库。

## License

MIT
