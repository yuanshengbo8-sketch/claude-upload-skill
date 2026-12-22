---
name: upload
description: 把当前这次 Claude 对话（以及对话里做出来的文件）上传到用户自己的 GitHub 私有仓库。用户输入 /upload，或明确说"上传到 GitHub / 把这次对话传到 GitHub / 备份这次对话"时使用。同一个对话再次上传会覆盖旧的那份，新对话会新增。
argument-hint: "[备注，或要一起上传的文件/文件夹]"
---

# /upload：把这次对话上传到 GitHub

用本技能目录下的 `upload.py` 完成上传。它只用 Python 标准库和 git。

- Mac / Linux 用 `python3`，Windows 用 `python`。
- 脚本路径：本技能所在目录下的 `upload.py`（技能加载时会给出 Base directory）。

用户输入的参数：`$ARGUMENTS`

## 步骤

1. **直接运行上传**，不要先问问题：

   ```
   python3 "<技能目录>/upload.py" [--note "备注"] [--files 路径1 路径2 ...]
   ```

   - 参数里的普通文字当作 `--note`。
   - 参数里提到的文件或文件夹放进 `--files`。
   - 用户没有点名文件时，把**这次对话里你创建或修改过的文件**放进 `--files`（你自己知道是哪些）；一个都没有就不传 `--files`。不要把整个工作目录都传上去，除非用户明确要求。
   - 用户只想传对话、不要文件时（例如"只传对话"），不传 `--files`。

2. **如果输出以 `NEED_SETUP` 开头**（第一次使用，还没设置仓库）：
   - 问用户一次：传到哪个仓库？给两个选项：新建一个私有仓库 `claude-conversations`（推荐），或用户自己填一个已有仓库（`用户名/仓库名`）。
   - 新建：先用 `gh api user -q .login` 拿到用户名，再运行 `upload.py --set-repo 用户名/claude-conversations --create`。本机没有 `gh` 时，请用户自己在 GitHub 网页上建一个**私有**仓库后把名字告诉你。
   - 已有仓库：运行 `upload.py --set-repo 用户名/仓库名`。
   - 设置好后回到第 1 步。

3. **把结果告诉用户**：一两句话，包含脚本输出的 GitHub 地址；有"跳过"的文件要原样说明。

## 规则

- 仓库是公开的时，脚本会拒绝上传。不要自己加 `--allow-public`，除非用户看到提示后明确说要传到公开仓库。
- 脚本会自动跳过看起来像密钥/凭证的文件（`.env`、`credentials`、`token`、私钥等）。不要改名绕过。
- 上传失败时把脚本的错误原样告诉用户，不要改用别的方式推送。
- 其他用法：`upload.py --status` 查看当前设置的仓库；`--no-raw` 只传整理好的 Markdown，不传原始记录。

## 上传后仓库里的样子

```
README.md                         所有对话的目录
conversations/
  2026-12-22_a1b2c3d4/            一个对话一个文件夹（日期 + 对话 ID 前 8 位）
    conversation.md               整理好的可读版本
    transcript.jsonl              原始记录
    meta.json
    files/                        一起上传的文件
```
