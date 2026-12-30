"""Download the official AiiDA documentation into the knowledge base.

Usage:  python -m rag.fetch_docs

The pages are cleaned to plain Markdown and written to rag/official_docs. The index picks
them up the next time the app starts. Without them the app still works on the curated notes.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

from config.settings import OFFICIAL_DIR

SOURCES = [
    {
        "repo": "aiidateam/aiida-core",
        "ref": "v2.9.4",
        "url": "https://aiida.readthedocs.io/projects/aiida-core/en/v2.9.4/",
        "include": r"(intro|installation|tutorials|howto|topics)/|reference/(cheatsheet|command_line|core_plugins)",
    },
    {
        "repo": "aiidateam/aiida-quantumespresso",
        "ref": "v5.1.0",
        "url": "https://aiida-quantumespresso.readthedocs.io/en/v5.1.0/",
        "include": r"(get_started|howto|topics|tutorials)/|reference/(monitors|migration)",
    },
]

UNDERLINE = re.compile(r"^([=\-~^\"'*+#.])\1{2,}\s*$")
# Directives whose whole body is noise for retrieval.
SKIP_BLOCKS = {"toctree", "image", "figure", "literalinclude", "raw", "grid-item-card", "button-ref",
               "include", "aiida-workchain", "aiida-calcjob", "autoclass", "automodule"}
CODE_BLOCKS = {"code-block", "code", "sourcecode", "parsed-literal", "code-cell", "ipython"}
ADMONITIONS = {"note", "important", "warning", "tip", "attention", "hint", "caution", "seealso", "danger"}


def _inline(text: str) -> str:
    text = re.sub(r":[\w:+-]+:`([^`<]+?)\s*<[^`>]*>`", r"\1", text)      # :ref:`text <target>`
    text = re.sub(r"\{[\w:+-]+\}`([^`<]+?)\s*<[^`>]*>`", r"\1", text)    # {ref}`text <target>`
    text = re.sub(r"(?::[\w:+-]+:|\{[\w:+-]+\})`[~!]?([^`]+)`", r"`\1`", text)
    text = re.sub(r"`([^`<]+?)\s*<[^`>]*>`_{1,2}", r"\1", text)
    text = re.sub(r"\|(\w[\w ]*)\|", r"\1", text)
    if text.count("|") == 1:                                             # line block, not a table
        text = re.sub(r"^(\s*(?:\*\s+)?)\| ", r"\1", text)
    return text.replace("``", "`")


def _block(lines: list[str], start: int, indent: int) -> tuple[list[str], int]:
    """Return the dedented lines indented deeper than `indent`, and the index after them."""
    end = start
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > indent):
        end += 1
    body = lines[start:end]
    while body and re.match(r"\s*:[\w-]+:", body[0]):
        body = body[1:]
    margins = [len(x) - len(x.lstrip()) for x in body if x.strip()]
    cut = min(margins, default=0)
    return [x[cut:] for x in body], end


def clean_rst(text: str) -> str:
    lines, out, levels, i = text.splitlines(), [], [], 0
    while i < len(lines):
        line = lines[i]
        indent = len(line) - len(line.lstrip())
        directive = re.match(r"\s*\.\. ([\w:-]+)::\s*(.*)", line)
        if directive:
            name, arg = directive.groups()
            if name in SKIP_BLOCKS:
                _, i = _block(lines, i + 1, indent)
            elif name in CODE_BLOCKS:
                body, i = _block(lines, i + 1, indent)
                out += ["", f"```{arg}", *"\n".join(body).strip("\n").splitlines(), "```", ""]
            else:
                body, i = _block(lines, i + 1, indent)
                label = f"{name.capitalize()}: " if name in ADMONITIONS else ""
                # The body can hold nested directives, so clean it with the same rules.
                out += ["", label + _inline(arg), clean_rst("\n".join(body)), ""]
            continue
        if re.match(r"\s*\.\. ", line) or line.strip() == "..":   # labels and comments
            _, i = _block(lines, i + 1, indent)
            continue
        following = lines[i + 1] if i + 1 < len(lines) else ""
        if line.strip() and not indent and UNDERLINE.match(following) and not UNDERLINE.match(line):
            mark = following[0]
            if mark not in levels:
                levels.append(mark)
            out += ["", "#" * (levels.index(mark) + 1) + " " + _inline(line.strip()), ""]
            i += 2
            continue
        if UNDERLINE.match(line):
            i += 1
            continue
        if line.rstrip().endswith("::"):                          # literal block
            out.append(_inline(line.rstrip()[:-1]))
            body, i = _block(lines, i + 1, indent)
            out += ["", "```", *"\n".join(body).strip("\n").splitlines(), "```", ""]
            continue
        out.append(_inline(line.rstrip()))
        i += 1
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def clean_myst(text: str) -> str:
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
    out, skipping, stack = [], None, []
    for line in text.splitlines():
        fence = re.match(r"\s*(`{3,}|:{3,})\s*(?:\{([\w:-]+)\}\s*(.*)|(\w*))\s*$", line)
        if skipping:
            if fence and fence.group(1) == skipping and not fence.group(2) and not fence.group(4):
                skipping = None
            continue
        if fence:
            marks, name, arg, language = fence.groups()
            if name in SKIP_BLOCKS:
                skipping = marks
            elif name in CODE_BLOCKS or (marks[0] == "`" and not name and (language or not stack)):
                stack.append("code")
                out.append("```" + ("python" if name == "code-cell" else (arg or language or "")))
            elif name:
                stack.append("text")
                out.append((f"{name.capitalize()}: " if name in ADMONITIONS else "") + _inline(arg or ""))
            elif stack and stack.pop() == "code":
                out.append("```")
            continue
        if "code" in stack:
            if not re.match(r":[\w-]+:", line):
                out.append(line)
        elif not re.match(r"\([\w:.-]+\)=\s*$|:[\w-]+:|%", line):
            out.append(_inline(line))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def main() -> None:
    with httpx.Client(timeout=30, follow_redirects=True) as http:
        jobs = []
        for source in SOURCES:
            tree = http.get(f"https://api.github.com/repos/{source['repo']}/git/trees/{source['ref']}?recursive=1")
            tree.raise_for_status()
            for entry in tree.json()["tree"]:
                match = re.match(r"docs/source/(.+)\.(rst|md)$", entry["path"])
                if match and re.match(source["include"], match[1]) and not match[1].endswith("index"):
                    jobs.append((source, entry["path"], match[1], match[2]))

        def fetch(job) -> tuple[str, str]:
            source, path, page, kind = job
            reply = http.get(f"https://raw.githubusercontent.com/{source['repo']}/{source['ref']}/{path}")
            reply.raise_for_status()
            body = clean_rst(reply.text) if kind == "rst" else clean_myst(reply.text)
            name = source["repo"].split("/")[1] + "__" + page.replace("/", "__") + ".md"
            return name, f"<!-- source: {source['url']}{page}.html -->\n{body}\n"

        # Download everything before writing, so a network error leaves the old copy intact.
        with ThreadPoolExecutor(8) as pool:
            pages = list(pool.map(fetch, jobs))

    OFFICIAL_DIR.mkdir(parents=True, exist_ok=True)
    for name, body in pages:
        (OFFICIAL_DIR / name).write_text(body, encoding="utf-8")
    print(f"Saved {len(pages)} pages to {OFFICIAL_DIR}")


if __name__ == "__main__":
    main()
