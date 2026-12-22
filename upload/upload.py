#!/usr/bin/env python3
"""把当前 Claude 对话（和指定的文件）上传到你自己的 GitHub 私有仓库。

用法：
  upload.py --set-repo 用户名/仓库名 [--create]   第一次设置仓库（--create 会用 gh 新建私有仓库）
  upload.py [--note 备注] [--files 路径 ...]      上传当前对话
  upload.py --status                              查看当前设置

同一个对话再次上传会覆盖原来的那一份，新对话会新增一个文件夹；旧版本留在 GitHub 历史里。
只用 Python 标准库，需要本机有 git。
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
STATE_DIR = Path(os.environ.get("UPLOAD_STATE_DIR") or CLAUDE_DIR)
CONFIG = STATE_DIR / "upload-config.json"
REPO_DIR = STATE_DIR / "upload-repo"
MAX_BYTES = 95 * 1024 * 1024  # GitHub 不收超过 100MB 的单个文件
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}
SECRET_NAME = re.compile(
    r"(^\.env($|\.)|credential|^auth\.json$|^id_(rsa|ed25519|ecdsa)|\.pem$|\.p12$|\.key$|token)", re.I
)


def die(msg):
    print("错误：" + msg, file=sys.stderr)
    sys.exit(1)


def run(cmd, cwd=None, check=True):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        die("命令失败：%s\n%s" % (" ".join(cmd), (p.stderr or p.stdout).strip()))
    return p


def git(*args, cwd=None, check=True):
    cmd = ["git"]
    if shutil.which("gh"):
        # 用 gh 已登录的账号做 git 凭证，不需要另外配置
        cmd += ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
    return run(cmd + list(args), cwd=cwd, check=check)


# ---------- 仓库设置 ----------

def parse_repo(spec):
    """返回 (clone_url, 'owner/name' 或 None)。"""
    spec = spec.strip()
    m = re.fullmatch(r"([\w.-]+)/([\w.-]+?)(\.git)?", spec)
    if m:
        slug = "%s/%s" % (m.group(1), m.group(2))
        return "https://github.com/%s.git" % slug, slug
    m = re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(\.git)?/?$", spec)
    if m:
        return spec, "%s/%s" % (m.group(1), m.group(2))
    return spec, None


def is_public(slug):
    """True=公开，False=私有或不存在，None=查不到。"""
    if shutil.which("gh"):
        p = run(["gh", "repo", "view", slug, "--json", "visibility", "-q", ".visibility"], check=False)
        if p.returncode == 0:
            return p.stdout.strip().upper() == "PUBLIC"
    try:
        req = urllib.request.Request("https://api.github.com/repos/" + slug, headers={"User-Agent": "upload-skill"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None


def load_config():
    if not CONFIG.exists():
        return None
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def set_repo(spec, create):
    url, slug = parse_repo(spec)
    if create:
        if not slug:
            die("--create 需要 用户名/仓库名 这种写法")
        if not shutil.which("gh"):
            die("本机没有 gh，无法自动建仓库。请先在 GitHub 网页上建一个私有仓库。")
        p = run(["gh", "repo", "view", slug], check=False)
        if p.returncode != 0:
            run(["gh", "repo", "create", slug, "--private", "--description", "Claude 对话备份"])
            print("已新建私有仓库：" + slug)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({"repo": spec, "url": url, "slug": slug}, ensure_ascii=False, indent=2), encoding="utf-8")
    if REPO_DIR.exists():
        cur = git("remote", "get-url", "origin", cwd=REPO_DIR, check=False).stdout.strip()
        if cur != url:
            die("本地已有另一个仓库的副本（%s）。确认不需要后删除文件夹 %s 再重试。" % (cur, REPO_DIR))
    print("仓库已设置：" + (slug or url))


def ensure_clone(cfg):
    if not (REPO_DIR / ".git").exists():
        git("clone", "-q", cfg["url"], str(REPO_DIR))
    if not git("config", "user.email", cwd=REPO_DIR, check=False).stdout.strip():
        git("config", "user.name", "claude-upload", cwd=REPO_DIR)
        git("config", "user.email", "upload@localhost", cwd=REPO_DIR)
    if git("rev-parse", "-q", "--verify", "HEAD", cwd=REPO_DIR, check=False).returncode == 0:
        git("pull", "-q", "--rebase", cwd=REPO_DIR, check=False)  # 其他电脑也可能传过


# ---------- 找到并转换对话 ----------

def find_transcript(session):
    sid = session or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")
    if not sid:
        die("不知道当前对话的 ID，请用 --session 指定。")
    hits = list((CLAUDE_DIR / "projects").glob("*/%s.jsonl" % sid))
    if not hits:
        die("找不到对话记录文件：%s.jsonl（在 %s 下）" % (sid, CLAUDE_DIR / "projects"))
    return sid, max(hits, key=lambda p: p.stat().st_mtime)


def local_time(ts):
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    except Exception:
        return None


def clean_user_text(t):
    t = re.sub(r"<system-reminder>.*?</system-reminder>", "", t, flags=re.S)
    t = re.sub(r"<(local-command-stdout|command-message|command-name)>.*?</\1>", "", t, flags=re.S)
    return t.strip()


def tool_line(b):
    inp = b.get("input") or {}
    hint = inp.get("description") or inp.get("file_path") or inp.get("pattern") or inp.get("query") or inp.get("url") or ""
    hint = str(hint).replace("\n", " ")[:120]
    return "- `%s`%s" % (b.get("name", "工具"), ("：" + hint) if hint else "")


def convert(path):
    """返回 (markdown 正文, 元信息)。"""
    out, title, first_ts, cwd, last_role = [], None, None, None, None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                o = json.loads(line)
            except Exception:
                continue
            t = o.get("type")
            if t == "custom-title":
                title = o.get("customTitle") or o.get("title") or title
                continue
            if t not in ("user", "assistant") or o.get("isSidechain") or o.get("isMeta"):
                continue
            first_ts = first_ts or o.get("timestamp")
            cwd = cwd or o.get("cwd")
            content = (o.get("message") or {}).get("content")
            blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
            parts = []
            for b in blocks:
                if b.get("type") == "text":
                    txt = clean_user_text(b.get("text", "")) if t == "user" else b.get("text", "").strip()
                    if txt:
                        parts.append(txt)
                elif b.get("type") == "tool_use" and t == "assistant":
                    parts.append(tool_line(b))
            if not parts:
                continue
            if t != last_role:
                when = local_time(o.get("timestamp") or "")
                stamp = when.strftime(" · %m-%d %H:%M") if when else ""
                out.append("\n## %s%s\n" % ("👤 我" if t == "user" else "🤖 Claude", stamp))
                last_role = t
            out.append("\n".join(parts) if all(p.startswith("- `") for p in parts) else "\n\n".join(parts))
    return "\n".join(out).strip() + "\n", {"title": title, "first_ts": first_ts, "cwd": cwd}


# ---------- 复制附加文件 ----------

def copy_extra(paths, cwd, dest):
    copied, skipped = 0, []
    base = Path(cwd).resolve() if cwd else None

    def one(src, rel):
        nonlocal copied
        if SECRET_NAME.search(src.name):
            skipped.append("%s（看起来是凭证/密钥，未上传）" % src)
            return
        if src.stat().st_size > MAX_BYTES:
            skipped.append("%s（超过 95MB）" % src)
            return
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        copied += 1

    for raw in paths:
        p = Path(raw).expanduser()
        if not p.is_absolute() and base:
            p = base / p
        if not p.exists():
            skipped.append("%s（不存在）" % raw)
            continue
        p = p.resolve()
        try:
            rel_root = p.relative_to(base) if base else Path(p.name)
        except ValueError:
            rel_root = Path(p.name)
        if p.is_file():
            one(p, rel_root)
        else:
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for name in files:
                    src = Path(root) / name
                    one(src, rel_root / src.relative_to(p))
    return copied, skipped


def write_index(conv_root):
    rows = []
    for meta_file in conv_root.glob("*/meta.json"):
        try:
            m = json.loads(meta_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        rows.append((m.get("date", ""), m.get("title") or "（未命名）", meta_file.parent.name, m.get("note") or ""))
    rows.sort(reverse=True)
    lines = ["# Claude 对话备份", "", "| 日期 | 标题 | 备注 |", "|---|---|---|"]
    for date, title, folder, note in rows:
        lines.append("| %s | [%s](conversations/%s/conversation.md) | %s |" % (
            date, title.replace("|", "\\|"), folder, note.replace("|", "\\|").replace("\n", " ")))
    (conv_root.parent / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------- 主流程 ----------

def upload(args):
    cfg = load_config()
    if not cfg:
        print("NEED_SETUP：还没设置上传到哪个仓库。")
        sys.exit(2)
    if cfg.get("slug") and not args.allow_public:
        if is_public(cfg["slug"]):
            die("仓库 %s 是公开的，对话内容会被所有人看到。请改成私有仓库，或加 --allow-public 明确允许。" % cfg["slug"])

    sid, tpath = find_transcript(args.session)
    body, meta = convert(tpath)
    when = local_time(meta["first_ts"] or "") or datetime.datetime.now()
    folder = "%s_%s" % (when.strftime("%Y-%m-%d"), sid[:8])
    title = meta["title"] or "对话 " + sid[:8]

    ensure_clone(cfg)
    conv_root = REPO_DIR / "conversations"
    dest = conv_root / folder
    dest.mkdir(parents=True, exist_ok=True)

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    header = "# %s\n\n- 对话开始：%s\n- 上次上传：%s\n" % (title, when.strftime("%Y-%m-%d %H:%M"), now)
    if args.note:
        header += "- 备注：%s\n" % args.note
    (dest / "conversation.md").write_text(header + "\n---\n" + body, encoding="utf-8")

    if not args.no_raw:
        if tpath.stat().st_size <= MAX_BYTES:
            shutil.copy2(tpath, dest / "transcript.jsonl")
        else:
            print("提示：原始记录超过 95MB，只上传了整理后的 conversation.md")

    copied, skipped = (0, [])
    if args.files:
        copied, skipped = copy_extra(args.files, args.cwd or meta["cwd"] or os.getcwd(), dest / "files")

    (dest / "meta.json").write_text(json.dumps({
        "session_id": sid, "title": title, "date": when.strftime("%Y-%m-%d"),
        "last_upload": now, "note": args.note or "", "cwd": meta["cwd"],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    write_index(conv_root)

    git("add", "-A", cwd=REPO_DIR)
    if git("diff", "--cached", "--quiet", cwd=REPO_DIR, check=False).returncode != 0:
        git("commit", "-q", "-m", "upload: %s (%s)" % (title, sid[:8]), cwd=REPO_DIR)
        changed = True
    else:
        changed = False
    p = git("push", "-q", "-u", "origin", "HEAD", cwd=REPO_DIR, check=False)
    if p.returncode != 0:
        die("上传到 GitHub 失败：%s\n本地副本在 %s，内容没丢，稍后重试即可。" % (p.stderr.strip(), REPO_DIR))

    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=REPO_DIR).stdout.strip()
    print("上传成功" if changed else "没有新变化（GitHub 上已是最新）")
    print("对话：%s" % title)
    if args.files:
        print("附加文件：%d 个" % copied)
    for s in skipped:
        print("跳过：" + s)
    if cfg.get("slug"):
        print("地址：https://github.com/%s/tree/%s/conversations/%s" % (cfg["slug"], branch, folder))


def main():
    ap = argparse.ArgumentParser(description="把当前 Claude 对话上传到 GitHub")
    ap.add_argument("--set-repo", metavar="用户名/仓库名")
    ap.add_argument("--create", action="store_true", help="和 --set-repo 一起用：仓库不存在就新建私有仓库")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--session", help="对话 ID，默认取当前对话")
    ap.add_argument("--cwd", help="相对路径的基准目录，默认取对话的工作目录")
    ap.add_argument("--note", help="备注，会写进文档开头和目录")
    ap.add_argument("--files", nargs="*", default=[], help="要一起上传的文件或文件夹")
    ap.add_argument("--no-raw", action="store_true", help="不上传原始 transcript.jsonl")
    ap.add_argument("--allow-public", action="store_true")
    args = ap.parse_args()

    if not shutil.which("git"):
        die("本机没有 git。Mac 上运行 xcode-select --install；Windows 上安装 Git for Windows。")
    if args.status:
        cfg = load_config()
        print("仓库：" + ((cfg.get("slug") or cfg.get("url")) if cfg else "未设置"))
        return
    if args.set_repo:
        set_repo(args.set_repo, args.create)
        return
    upload(args)


if __name__ == "__main__":
    main()
