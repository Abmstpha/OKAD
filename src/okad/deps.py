"""Read each source file and work out what it depends on.

Everything here is text matching. Scanned code is never imported or executed.
"""

from __future__ import annotations

import posixpath
import re
from bisect import bisect_right
from collections import defaultdict, deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from itertools import pairwise
from pathlib import Path
from typing import Any

MAX_BYTES = 600_000

JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte")
C_HEADER_EXT = (".h", ".hh", ".hpp", ".hxx")
C_SOURCE_EXT = (".c", ".cc", ".cpp", ".cxx")
C_EXT = (*C_HEADER_EXT, *C_SOURCE_EXT)
VERBS = "get|post|put|patch|delete"

_NOISE = re.compile(
    r"(^|/)(tests?|__tests__|__mocks__|spec|e2e|fixtures|stories|cypress)/"
    r"|(^|/)(test_[^/]*|conftest)\.py$"
    r"|[._-](test|spec|stories|min|d)\.\w+$|_test\.(go|py|rb)$",
    re.IGNORECASE,
)

_JS_IMPORT = re.compile(r"""(?:\bfrom|\bimport|\brequire\s*\(|\bimport\s*\()\s*['"]([^'"\n]+)['"]""")
_PY_FROM = re.compile(r"^[ \t]*from[ \t]+([.\w]+)[ \t]+import[ \t]+(\([^)]*\)|[^\n#]+)", re.MULTILINE)
_PY_IMPORT = re.compile(r"^[ \t]*import[ \t]+([\w., \t]+)", re.MULTILINE)
_GO_BLOCK = re.compile(r"^import\s*(?:\(([^)]*)\)|[\w.]*\s*(\"[^\"\n]+\"))", re.MULTILINE)
_JVM_IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)", re.MULTILINE)
_PHP_USE = re.compile(r"^\s*use\s+([\w\\]+)", re.MULTILINE)
_C_INCLUDE = re.compile(r"""^[ \t]*#[ \t]*include[ \t]*(["<])([^">\n]+)[">]""", re.MULTILINE)
_RB_REQUIRE = re.compile(r"""^\s*require(?:_relative)?\s*\(?['"]([^'"\n]+)['"]""", re.MULTILINE)
_RS_USE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:use\s+crate::([\w:]+)|mod\s+(\w+)\s*;)", re.MULTILINE)
_RS_EXTERN = re.compile(r"^\s*use\s+(\w+)", re.MULTILINE)

# `x.get("/path"` is a route when x is a router and an outgoing call when x is an HTTP client.
_VERB_CALL = re.compile(
    rf"""\.\s*({VERBS}|all|route|handle|handlefunc)\s*(?:<[^>()\n]*>)?\(\s*f?['"`]([^'"`\n]*)['"`]""", re.IGNORECASE
)
_RECEIVER = re.compile(r"(@?)([\w$]+)\s*$")
_ROUTER = re.compile(r"(?:app|router|server|fastify|mux|bp|blueprint|group|hono|routes?)$|^[reg]$", re.IGNORECASE)
_CLIENT = re.compile(r"(?:axios|api|client|http|ky|requests)$", re.IGNORECASE)
_GO_PATTERN = re.compile(r"^(GET|POST|PUT|PATCH|DELETE)\s+(/.*)$")
_ROUTE_METHODS = re.compile(r"methods\s*=\s*[\[(]([^\])]*)")
_ROUTER_PREFIX = re.compile(r"""(?:APIRouter|Blueprint)\([^)]*?(?:url_)?prefix\s*=\s*['"]([^'"\n]+)['"]""")
_NEST_ROUTE = re.compile(r"""^\s*@(Get|Post|Put|Patch|Delete|All)\(\s*(?:['"`]([^'"`\n]*)['"`])?\s*\)""", re.MULTILINE)
_NEST_CONTROLLER = re.compile(r"""@Controller\(\s*['"`]([^'"`\n]*)['"`]""")
_SPRING_ROUTE = re.compile(r"""@(Get|Post|Put|Patch|Delete)Mapping(?:\(\s*(?:(?:value|path)\s*=\s*)?"([^"\n]*)")?""")
_SPRING_PREFIX = re.compile(r"""@RequestMapping\(\s*(?:(?:value|path)\s*=\s*)?"([^"\n]*)\"""")
_LARAVEL_ROUTE = re.compile(rf"""\bRoute::({VERBS})\(\s*['"]([^'"\n]+)['"]""")
_DJANGO_ROUTE = re.compile(r"""\b(?:re_)?path\(\s*r?['"]([^'"\n]*)['"]\s*,""")
_CLI_COMMAND = re.compile(r"""@\w*(?:app|cli|main|group)\w*\.command\(\s*['"]([\w:-]+)['"]|\.add_parser\(\s*['"]([\w:-]+)['"]""")
_NEXT_METHOD = re.compile(r"export\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE)\b")

_FETCH = re.compile(r"""\b(?:fetch|useFetch|useSWR|axios|ky)\s*(?:<[^>()\n]*>)?\(\s*['"`]([^'"`\n]+)['"`]""")
_API_LITERAL = re.compile(r"""['"`}](/(?:api|v\d)/[^'"`\n]*)['"`]""")
_NAVIGATE = re.compile(r"""(?:href=|to=|push\(|replace\(|redirect\(|navigate\()\{?\s*['"`](/[^'"`\n]*)['"`]""")

_JS_NAMES = re.compile(r"""\b(import|export)\s+(?:type\s+)?([\w$*{][^'";()=]*?)\s*\bfrom\s*['"]([^'"\n]+)['"]""")
_JS_EXPORT = re.compile(r"\bexport\s+(?:declare\s+)?(?:async\s+)?(?:function\*?|const|let|class|type|interface|enum)\s+(\w+)")
_JS_EXPORT_LIST = re.compile(r"\bexport\s*(?:type\s*)?\{([^}]*)\}(?!\s*from)")
_PY_EXPORT = re.compile(r"^(?:(?:async\s+)?def|class)\s+(\w+)|^(\w+)\s*(?::[^=\n]+)?=", re.MULTILINE)
_BLOCK_NAME = re.compile(
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:def|class|function\*?|const|let|var|func|fn)\s+(\w+)|(\w+)\s*(?::[^=\n]+)?="
)

_TABLE_DEFS = (
    re.compile(r"""\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?["`\[]?(?:\w+["`\]]?\.["`\[]?)?(\w+)""", re.IGNORECASE),
    re.compile(r"""\b(?:pg|mysql|sqlite)Table\(\s*['"`](\w+)['"`]"""),
    re.compile(r"""__tablename__\s*=\s*['"](\w+)['"]"""),
)
_PRISMA_MODEL = re.compile(r"^model\s+(\w+)\s*\{", re.MULTILINE)
_DJANGO_MODEL = re.compile(r"^class\s+(\w+)\([^)]*\bmodels\.Model\b", re.MULTILINE)
# Name used in code -> table name, e.g. `export const orders = pgTable("order"`.
_TABLE_ALIASES = (
    re.compile(r"""\b(\w+)\s*=\s*(?:pg|mysql|sqlite)Table\(\s*['"`](\w+)['"`]"""),
    re.compile(r"""^class\s+(\w+)\([^\n]*\n(?:(?!^class\s)[^\n]*\n){0,12}?\s+__tablename__\s*=\s*['"](\w+)['"]""", re.MULTILINE),
)
_SQL_REF = re.compile(r"""\b(from|join|insert\s+(?:or\s+\w+\s+)?into|update|delete\s+from)\s+["`]?(?:\w+\.)?(\w+)["`]?(?!\s*import\b)""", re.IGNORECASE)
_CLIENT_REF = re.compile(r"""\.from\(\s*['"`](\w+)['"`]\s*\)\s*\.?\s*(\w*)""")
_PRISMA_REF = re.compile(r"\b(?:prisma|db|tx)\.(\w+)\.(\w+)\(")
_ORM_REF = re.compile(r"\b(from|select|query|insert|update|delete)\(\s*(\w+)")
_DJANGO_REF = re.compile(r"\b(\w+)\.objects\.(\w+)")
_WRITE = re.compile(r"insert|update|delete|create|upsert|save", re.IGNORECASE)

# Packages that mean "this app talks to an outside system".
SERVICES = {
    "Stripe": "stripe @stripe/", "OpenAI": "openai @ai-sdk/openai langchain_openai",
    "Anthropic": "anthropic @anthropic-ai/ @ai-sdk/anthropic langchain_anthropic",
    "Google AI": "google.generativeai google.genai @google/genai @google/generative-ai @ai-sdk/google",
    "AI SDK": "ai", "LangChain": "langchain langgraph @langchain/", "ElevenLabs": "elevenlabs @elevenlabs/",
    "Supabase": "supabase @supabase/", "Firebase": "firebase firebase-admin firebase_admin",
    "PostgreSQL": "pg postgres libpq-fe psycopg psycopg2 asyncpg @neondatabase/ @vercel/postgres github.com/jackc/pgx github.com/lib/pq",
    "MySQL": "mysql mysql2 pymysql github.com/go-sql-driver/mysql", "SQLite": "sqlite3 better-sqlite3 aiosqlite",
    "MongoDB": "mongodb mongoose pymongo motor go.mongodb.org/mongo-driver",
    "Redis": "redis ioredis hiredis @upstash/redis @vercel/kv github.com/redis/go-redis",
    "Job queue": "bullmq bull celery rq inngest @upstash/qstash sidekiq", "Kafka": "kafkajs kafka confluent_kafka librdkafka",
    "RabbitMQ": "amqplib pika", "AWS": "aws-sdk @aws-sdk/ boto3 github.com/aws/aws-sdk-go", "Blob storage": "@vercel/blob",
    "Google Cloud": "@google-cloud/ google.cloud", "Resend": "resend", "SendGrid": "@sendgrid/ sendgrid",
    "Email (SMTP)": "nodemailer smtplib", "Twilio": "twilio", "Slack": "@slack/ slack_sdk",
    "Clerk": "@clerk/", "Auth.js": "next-auth @auth/", "Better Auth": "better-auth", "Sentry": "@sentry/ sentry_sdk",
    "PostHog": "posthog posthog-js posthog-node", "Pinecone": "pinecone @pinecone-database/",
    "Qdrant": "qdrant_client @qdrant/", "Elasticsearch": "elasticsearch @elastic/", "Algolia": "algoliasearch",
}  # fmt: skip
_SERVICE_OF = {pkg: name for name, pkgs in SERVICES.items() for pkg in pkgs.split()}


@dataclass
class FileFacts:
    """What one source file declares and touches."""

    imports: set[str] = field(default_factory=set)
    services: set[str] = field(default_factory=set)
    routes: list[tuple[str, str]] = field(default_factory=list)
    calls: set[str] = field(default_factory=set)
    navigates: set[str] = field(default_factory=set)
    table_refs: set[tuple[str, bool]] = field(default_factory=set)  # (name in code, is write)
    defines: set[str] = field(default_factory=set)
    methods: list[str] = field(default_factory=list)
    exports: set[str] = field(default_factory=set)
    wanted: dict[str, set[str] | None] = field(default_factory=dict)  # imported file -> names, None = all
    reexports: list[tuple[str, set[str] | None]] = field(default_factory=list)
    has_logic: bool = False


def scan(root: Path, detect: dict[str, Any]) -> tuple[dict[str, FileFacts], dict[str, str]]:
    """Return per-file facts, and every known table (name used in code -> table name)."""
    groups = detect["files"]
    code = [f for f in groups["code"] if not _NOISE.search(f)]
    configs = {f: text for f in groups.get("config", []) if (text := _read(root / f))}
    resolver = Resolver(code, configs)
    facts: dict[str, FileFacts] = {}
    tables: dict[str, str] = {}
    for rel in code:
        if (text := _read(root / rel)) is not None:
            facts[rel] = _read_facts(rel, text, resolver, tables)
            if len(facts[rel].routes) > 1:
                facts |= _split_routes(rel, text, facts[rel], resolver)
    _see_through_barrels(facts)
    for rel in groups.get("schema", []):
        text = _read(root / rel) or ""
        names = {m for p in (_TABLE_DEFS[0], _PRISMA_MODEL) for m in p.findall(text)}
        tables.update({n.lower(): n for n in names})
    return facts, tables


def _read(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def _read_facts(rel: str, text: str, resolver: Resolver, tables: dict[str, str]) -> FileFacts:
    f = FileFacts()
    f.routes = list(dict.fromkeys((m, p) for m, p, _ in _routes(rel, text)))
    f.methods = list(dict.fromkeys(_NEXT_METHOD.findall(text)))
    f.has_logic = any(k in text for k in ("def ", "function", "class ", "=>", "func ", "fn ")) or (
        rel.endswith(C_EXT) and "{" in text
    )
    f.defines = {m for p in _TABLE_DEFS for m in p.findall(text)} | set(_DJANGO_MODEL.findall(text))
    tables.update({n.lower(): n for n in f.defines})
    for pattern in _TABLE_ALIASES:
        tables.update({alias: table for alias, table in pattern.findall(text)})
    if rel.endswith(".py"):
        f.exports = {a or b for a, b in _PY_EXPORT.findall(text)}
    else:
        f.exports = set(_JS_EXPORT.findall(text)) | {n for m in _JS_EXPORT_LIST.findall(text) for n in _names(m, last=True)}
    _read_uses(f, rel, text, resolver)
    return f


def _read_uses(f: FileFacts, rel: str, text: str, resolver: Resolver) -> None:
    """Record everything `text` reaches: files, services, URLs and tables."""
    for spec, targets in resolver.imports(rel, text):
        if name := None if targets else service_of(spec):
            f.services.add(name)
        f.imports.update(t for t in targets if t != rel)
    _read_names(f, rel, text, resolver)

    urls = [m[1] for m in _FETCH.finditer(text)]
    for m in _VERB_CALL.finditer(text):
        if (who := _RECEIVER.search(text, max(0, m.start() - 40), m.start())) and _CLIENT.search(who[2]):
            urls.append(m[2])
    if rel.endswith(JS_EXT) and not f.routes:
        urls += _API_LITERAL.findall(text)
    f.calls = {p for u in urls if (p := url_path(u))}
    f.navigates = {p for u in _NAVIGATE.findall(text) if (p := url_path(u))}

    refs = [(n.lower(), verb) for verb, n in _SQL_REF.findall(text)]
    for pattern in (_CLIENT_REF, _PRISMA_REF, _DJANGO_REF):
        refs += [(n.lower(), verb) for n, verb in pattern.findall(text)]
    # Case is kept here so `query(Order)` counts and a local variable `order` does not.
    refs += [(n, verb) for verb, n in _ORM_REF.findall(text)]
    f.table_refs = {(n, bool(_WRITE.search(verb))) for n, verb in set(refs)}


def _read_names(f: FileFacts, rel: str, text: str, resolver: Resolver) -> None:
    """Record which names come from which file, so barrel files can be looked through."""

    def want(target: str, names: set[str] | None) -> None:
        old = f.wanted.get(target, set())
        f.wanted[target] = None if names is None or old is None else old | names

    if rel.endswith(".py"):
        for module, names in _PY_FROM.findall(text):
            for target in resolver.python_from(rel, module, names):
                if target.endswith("/__init__.py"):
                    want(target, _names(names, last=False))
        if rel.endswith("/__init__.py"):
            f.reexports = [
                (t, _names(names, last=False))
                for module, names in _PY_FROM.findall(text)
                for t in resolver.python_from(rel, module, names)
            ]
    elif rel.endswith(JS_EXT):
        for keyword, clause, spec in _JS_NAMES.findall(text):
            target = resolver.js(rel, spec)
            if target is None:
                continue
            names = None if "*" in clause else _names(clause, last=False)
            if keyword == "export":
                f.reexports.append((target, names))
            want(target, names)


def _names(clause: str, *, last: bool) -> set[str]:
    """Names in an import/export list; `a as b` gives `a`, or `b` when `last`."""
    found = set()
    for item in re.split(r"[,{}()]", clause):
        if words := [w for w in item.split() if w not in ("type", "as")]:
            found.add(words[-1 if last else 0])
    return found


def _see_through_barrels(facts: dict[str, FileFacts]) -> None:
    """Point imports at the file that defines a name instead of the index that re-exports it."""

    def origin(target: str, name: str, trail: tuple[str, ...] = ()) -> str | None:
        f = facts.get(target)
        if f is None or target in trail:
            return None
        if name in f.exports:
            return target
        for nxt, names in f.reexports:
            if (names is None or name in names) and (hit := origin(nxt, name, (*trail, target))):
                return hit
        return None

    updates = {}
    for rel, f in facts.items():
        direct = set(f.imports)
        for target, names in f.wanted.items():
            if target in direct and names and facts.get(target) and facts[target].reexports:
                hits = {origin(target, n) for n in names}
                if None not in hits:
                    direct.discard(target)
                    direct |= hits - {rel}
        updates[rel] = direct
    for rel, direct in updates.items():
        facts[rel].imports = direct


def join_headers(facts: dict[str, FileFacts]) -> dict[str, FileFacts]:
    """Count a C or C++ source and the header of the same name it includes as one file, the header."""
    joined = dict(facts)
    for rel, f in facts.items():
        stem, ext = posixpath.splitext(posixpath.basename(rel))
        if ext not in C_SOURCE_EXT or f.routes:
            continue
        names = {stem + e for e in C_HEADER_EXT}
        if header := next((h for h in sorted(f.imports) if posixpath.basename(h) in names and h in joined), None):
            h = joined[header]
            joined[header] = replace(
                h,
                imports=(h.imports | f.imports) - {header},
                services=h.services | f.services,
                calls=h.calls | f.calls,
                table_refs=h.table_refs | f.table_refs,
                defines=h.defines | f.defines,
                has_logic=h.has_logic or f.has_logic,
            )
            del joined[rel]
    return joined


def _split_routes(rel: str, text: str, whole: FileFacts, resolver: Resolver) -> dict[str, FileFacts]:
    """Give each route in a shared file its own facts, from the code its handler really uses.

    Keys look like `app/main.py#3`. Routes in one statement
    share the facts of that statement.
    """
    routes = list(_routes(rel, text))
    lines = (text[text.rfind("\n", 0, at) + 1 :] for _, _, at in routes)
    # Routes registered inside `create_app()` are one level in, so split at their level.
    blocks = _blocks(text, min(len(line) - len(line.lstrip(" \t")) for line in lines))
    named = {name: i for i, (_, name, _) in enumerate(blocks) if name}
    starts = [start for start, _, _ in blocks]
    words = [set(re.findall(r"\w+", body)) for _, _, body in blocks]
    is_import = [bool(re.match(r"\s*(?:import|from)\b|(?:const|let|var)\b[^\n]*\brequire\(", body)) for _, _, body in blocks]
    split: dict[str, FileFacts] = {}
    cache: dict[int, FileFacts] = {}
    for n, (method, path, at) in enumerate(routes):
        home = bisect_right(starts, at) - 1
        if home not in cache:
            line = blocks[home][2][: blocks[home][2].find("(")]
            seen, queue = {home}, [home]
            used: set[str] = set()
            while queue:
                here = queue.pop()
                fresh = words[here] - (set(re.findall(r"\w+", line)) if here == home else set())
                used |= fresh
                for name in fresh & named.keys():
                    if named[name] not in seen and not is_import[named[name]]:
                        seen.add(named[name])
                        queue.append(named[name])
            kept = [_used_import(body, used) for i, (_, _, body) in enumerate(blocks) if is_import[i]]
            kept += [blocks[i][2] for i in sorted(seen)]
            cache[home] = FileFacts(routes=whole.routes)
            _read_uses(cache[home], rel, "\n".join(kept), resolver)
        split[f"{rel}#{n}"] = replace(cache[home], routes=[(method, path)])
    return split


def _used_import(statement: str, used: set[str]) -> str:
    """Drop the names of an import statement that the handler does not use."""
    if m := _PY_FROM.match(statement):
        names = [n.strip() for n in re.split(r"[,()\n]", m[2]) if n.strip()]
        kept = [n for n in names if n.split()[-1] in used]
        return f"from {m[1]} import {', '.join(kept)}" if kept else ""
    clause = re.split(r"\bfrom\b|\brequire\b", statement, maxsplit=1)[0]
    return statement if used & set(re.findall(r"\w+", clause)) else ""


def _blocks(text: str, level: int) -> list[tuple[int, str, str]]:
    """Split source into statements indented up to `level`: (offset, declared name, text)."""
    cuts, offset, decorated = [0], 0, False
    for line in text.splitlines(keepends=True):
        code = line.lstrip(" \t")
        if len(line) - len(code) <= level and code[:1] not in "\r\n)]}#/*'\"`":
            if not decorated and offset:
                cuts.append(offset)
            decorated = code[0] == "@"
        offset += len(line)
    blocks = []
    for start, end in pairwise([*cuts, len(text)]):
        body = text[start:end]
        head = re.sub(r"\A\s*(?:@[^\n]*\n\s*)*", "", body)
        m = _BLOCK_NAME.match(head)
        blocks.append((start, (m[1] or m[2]) if m else "", body))
    return blocks


def service_of(spec: str) -> str | None:
    """Map a package specifier to the outside system it talks to."""
    if spec in _SERVICE_OF:
        return _SERVICE_OF[spec]
    parts = re.split(r"([/.])", spec)
    for end in range(len(parts) - 1, 0, -1):
        head = "".join(parts[:end])
        if head in _SERVICE_OF:
            return _SERVICE_OF[head]
    return None


def _routes(rel: str, text: str) -> Iterator[tuple[str, str, int]]:
    """Yield (method, path, offset) for every route or command registered in the file."""
    prefix = m[1] if (m := _ROUTER_PREFIX.search(text)) else ""
    for m in _VERB_CALL.finditer(text):
        who = _RECEIVER.search(text, max(0, m.start() - 40), m.start())
        if who is None or not _ROUTER.search(who[2]) or _commented(text, m.start()):
            continue
        verb, path = m[1].upper(), m[2]
        if go := _GO_PATTERN.match(path):
            verb, path = go.groups()
        if not path.startswith("/") and not (who[1] and path == ""):
            continue
        if verb in ("ROUTE", "HANDLE", "HANDLEFUNC", "ALL"):
            listed = _ROUTE_METHODS.search(text, m.end(), m.end() + 120) if who[1] else None
            verb = ",".join(re.findall(r"\w+", listed[1])) if listed else "ANY"
        yield verb.upper(), _join(prefix if who[1] else "", path), who.start()
    for pattern, base, exts in (
        (_NEST_ROUTE, _NEST_CONTROLLER, (".ts", ".js")),
        (_SPRING_ROUTE, _SPRING_PREFIX, (".java", ".kt")),
        (_LARAVEL_ROUTE, None, (".php",)),
    ):
        if rel.endswith(exts):
            prefix = m[1] if base and (m := base.search(text)) else ""
            for m in pattern.finditer(text):
                yield m[1].upper(), _join(prefix, m[2] or ""), m.start()
    if rel.endswith("urls.py"):
        for m in _DJANGO_ROUTE.finditer(text):
            yield "ANY", _join("", m[1].strip("^$")), m.start()
    if ".command(" in text or ".add_parser(" in text:
        for m in _CLI_COMMAND.finditer(text):
            yield "CLI", "/" + (m[1] or m[2]), m.start()


def _commented(text: str, at: int) -> bool:
    line = text[text.rfind("\n", 0, at) + 1 : at].lstrip()
    return line.startswith(("//", "#", "*", "/*"))


def _join(prefix: str, path: str) -> str:
    return "/" + "/".join(s for s in f"{prefix}/{path}".split("/") if s)


def url_path(raw: str) -> str | None:
    """Turn a URL used in code into a path with `*` for the dynamic parts."""
    raw = re.sub(r"^(?:https?://[^/]+|\$?\{[^}]*\})", "", raw)
    if not raw.startswith("/"):
        return None
    segments = [s for s in re.split(r"[?#]", raw, maxsplit=1)[0].split("/") if s]
    return "/" + "/".join("*" if "{" in s else s for s in segments)


class Resolver:
    """Resolve an import specifier to files inside the project."""

    def __init__(self, files: Iterable[str], configs: dict[str, str]) -> None:
        self.files = set(files)
        self.by_stem: dict[str, list[str]] = defaultdict(list)
        self.by_dir: dict[str, list[str]] = defaultdict(list)
        for f in sorted(self.files):
            self.by_stem[posixpath.splitext(posixpath.basename(f))[0]].append(f)
            self.by_dir[posixpath.dirname(f)].append(f)
        self.packages: dict[str, str] = {}
        self.aliases: list[tuple[str, str, str]] = []  # (config dir, alias prefix, target dir)
        self.go_modules: list[tuple[str, str]] = []
        for rel, text in configs.items():
            folder, name = posixpath.split(rel)
            if name == "package.json":
                if m := re.search(r'"name"\s*:\s*"([^"]+)"', text):
                    self.packages[m[1]] = folder
            elif name == "go.mod":
                if m := re.search(r"^module\s+(\S+)", text, re.MULTILINE):
                    self.go_modules.append((m[1], folder))
            else:
                base = m[1] if (m := re.search(r'"baseUrl"\s*:\s*"([^"]+)"', text)) else "."
                for alias, target in re.findall(r'"([^"\s]+?)\*"\s*:\s*\[\s*"([^"]*?)\*"', text):
                    self.aliases.append((folder, alias, posixpath.join(folder, base, target)))
        self.aliases.sort(key=lambda a: (-len(a[0]), -len(a[1])))

    def imports(self, rel: str, text: str) -> Iterator[tuple[str, list[str]]]:
        """Yield (specifier, files it resolves to). An empty list means a third-party package."""
        ext = posixpath.splitext(rel)[1]
        if ext in JS_EXT:
            for spec in set(_JS_IMPORT.findall(text)):
                hit = self.js(rel, spec)
                yield spec, [hit] if hit else []
        elif ext == ".py":
            yield from self._python(rel, text)
        elif ext == ".go":
            for block, single in _GO_BLOCK.findall(text):
                for spec in re.findall(r'"([^"\n]+)"', block or single):
                    yield spec, self._go(spec)
        elif ext in (".java", ".kt", ".php"):
            pattern = _PHP_USE if ext == ".php" else _JVM_IMPORT
            for spec in set(pattern.findall(text)):
                yield spec, self._qualified(re.split(r"[.\\]", spec))
        elif ext in C_EXT:
            for mark, spec in _C_INCLUDE.findall(text):
                hit = self._include(rel, spec, angled=mark == "<")
                if hit or mark == "<":
                    yield spec, [hit] if hit else []
        elif ext == ".rb":
            for spec in _RB_REQUIRE.findall(text):
                here = posixpath.normpath(posixpath.join(posixpath.dirname(rel), spec))
                yield spec, [f"{here}.rb"] if f"{here}.rb" in self.files else []
        elif ext == ".rs":
            for used, mod in _RS_USE.findall(text):
                hit = self._rust(rel, used.split("::") if used else [mod])
                yield used or mod, [hit] if hit else []
            for spec in _RS_EXTERN.findall(text):
                yield spec, []

    def _js_file(self, base: str) -> str | None:
        base = posixpath.normpath(base)
        if base in self.files:
            return base
        stem = re.sub(r"\.(js|jsx|mjs|cjs)$", "", base)
        for candidate in (stem, f"{stem}/index", f"{stem}/src/index"):
            for ext in JS_EXT:
                if candidate + ext in self.files:
                    return candidate + ext
        return None

    def js(self, rel: str, spec: str) -> str | None:
        folder = posixpath.dirname(rel)
        if spec.startswith("."):
            return self._js_file(posixpath.join(folder, spec))
        for scope, alias, target in self.aliases:
            inside = not scope or rel.startswith(scope + "/")
            if inside and spec.startswith(alias) and (hit := self._js_file(posixpath.join(target, spec[len(alias) :]))):
                return hit
        if spec.startswith(("@/", "~/", "$lib/")):
            tail = "lib/" + spec[5:] if spec.startswith("$lib/") else spec[2:]
            for up in _ancestors(folder):
                for base in ("src", ""):
                    if hit := self._js_file(posixpath.join(up, base, tail)):
                        return hit
        parts = spec.split("/")
        size = 2 if spec.startswith("@") else 1
        home = self.packages.get("/".join(parts[:size]))
        if home is None:
            return None
        tail = "/".join(parts[size:])
        return self._js_file(posixpath.join(home, tail)) or self._js_file(posixpath.join(home, "src", tail))

    def _python(self, rel: str, text: str) -> Iterator[tuple[str, list[str]]]:
        for module, names in _PY_FROM.findall(text):
            yield module, self.python_from(rel, module, names)
        for group in _PY_IMPORT.findall(text):
            for item in group.split(","):
                if words := item.split():
                    hit = self._py_file(self._py_roots(rel), words[0].replace(".", "/"))
                    yield words[0], [hit] if hit else []

    def python_from(self, rel: str, module: str, names: str) -> list[str]:
        path = module.lstrip(".")
        dots = len(module) - len(path)
        path = path.replace(".", "/")
        folder = posixpath.dirname(rel)
        roots = [posixpath.join(folder, *[".."] * (dots - 1))] if dots else self._py_roots(rel)
        hits = [h for n in _names(names, last=False) if (h := self._py_file(roots, posixpath.join(path, n)))]
        if not hits and (hit := self._py_file(roots, path)):
            hits.append(hit)
        return hits

    def _py_roots(self, rel: str) -> list[str]:
        return [p for up in _ancestors(posixpath.dirname(rel)) for p in (up, posixpath.join(up, "src"))]

    def _py_file(self, roots: list[str], path: str) -> str | None:
        for root in roots:
            base = posixpath.normpath(posixpath.join(root, path))
            for candidate in (f"{base}.py", f"{base}/__init__.py"):
                if candidate in self.files:
                    return candidate
        return None

    def _go(self, spec: str) -> list[str]:
        for module, folder in self.go_modules:
            if spec == module or spec.startswith(module + "/"):
                return self.by_dir.get(posixpath.normpath(posixpath.join(folder, spec[len(module) + 1 :])).lstrip("."), [])
        return []

    def _include(self, rel: str, spec: str, *, angled: bool) -> str | None:
        """Find a header next to the file, else the only project file whose path ends like `spec`."""
        near = posixpath.normpath(posixpath.join(posixpath.dirname(rel), spec))
        if not angled and near in self.files:
            return near
        tail = re.sub(r"^(?:\.\.?/)+", "", spec)
        stem = posixpath.splitext(posixpath.basename(tail))[0]
        found = [f for f in self.by_stem.get(stem, []) if f"/{f}".endswith(f"/{tail}")]
        if angled:
            found = [f for f in found if f == tail or f"/{f}".endswith(f"/include/{tail}")]
        return found[0] if len(found) == 1 else None

    def _qualified(self, parts: list[str]) -> list[str]:
        """Match `com.shop.OrderService` to the file whose folders end the same way."""
        for hit in self.by_stem.get(parts[-1], []):
            if len(parts) > 1 and posixpath.basename(posixpath.dirname(hit)).lower() == parts[-2].lower():
                return [hit]
        return []

    def _rust(self, rel: str, parts: list[str]) -> str | None:
        folder = posixpath.dirname(rel)
        source = rel[: rel.rfind("src/") + 4] if "src/" in rel else folder
        for base in (posixpath.join(source, *parts[:n]) for n in range(len(parts), 0, -1)):
            for candidate in (f"{base}.rs", f"{base}/mod.rs"):
                if candidate in self.files:
                    return candidate
        return None


def _ancestors(folder: str) -> Iterator[str]:
    while folder:
        yield folder
        folder = posixpath.dirname(folder)
    yield ""


def reverse(imports: dict[str, Iterable[str]]) -> dict[str, set[str]]:
    users: dict[str, set[str]] = defaultdict(set)
    for f, targets in imports.items():
        for t in targets:
            users[t].add(f)
    return users


def reach(start: str, graph: dict[str, Iterable[str]]) -> set[str]:
    """Everything reachable from `start`, excluding `start` itself."""
    seen, queue = {start}, deque([start])
    while queue:
        for nxt in graph.get(queue.popleft(), ()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen - {start}
