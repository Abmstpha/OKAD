"""The skeleton must find real relationships, and only real ones."""

from __future__ import annotations

from pathlib import Path

from okad.deps import reach, reverse, scan
from okad.detect import detect
from okad.extract import extract_skeleton, skeleton_brief, write_skeleton
from okad.merge import merge_story
from okad.model import StoryGraph
from okad.query import file_deps, path_between, query


def _project(root: Path, files: dict[str, str]) -> StoryGraph:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return extract_skeleton(root, detect(root))


def _links(graph: StoryGraph) -> set[tuple[str, str, str]]:
    return {(e.source, e.kind, e.target) for e in graph.edges}


NEXT_APP = {
    "package.json": '{"name": "shop"}',
    "packages/data/package.json": '{"name": "@shop/data"}',
    "packages/data/src/index.ts": 'export * from "./orders";\nexport * from "./users";\n',
    "packages/data/src/orders.ts": "export async function createOrder() { return sql`insert into orders values (1)` }\n",
    "packages/data/src/users.ts": "export async function getUser() { return sql`select * from users` }\n",
    "db/schema.sql": "create table orders (id int);\ncreate table if not exists users (id int);\n",
    "src/app/checkout/page.tsx": 'import { Pay } from "@/components/Pay";\nexport default function Page() { return <Pay /> }\n',
    "src/components/Pay.tsx": 'export function Pay() { return fetch(`/api/orders/${id}?x=1`, {method: "POST"}) }\n',
    "src/app/api/orders/[id]/route.ts": (
        'import { createOrder } from "@shop/data";\nimport Stripe from "stripe";\n'
        "export async function POST() { return createOrder() }\n"
    ),
    "src/app/api/orders/route.test.ts": 'app.get("/not-a-route", () => {})\n',
}


def test_next_monorepo_links_screen_to_route_to_table(tmp_path: Path) -> None:
    graph = _project(tmp_path, NEXT_APP)
    links = _links(graph)
    route = "route:POST:/api/orders/:id"
    assert ("screen:/checkout", "calls", route) in links
    orders = "service:packages/data/src/orders.ts"
    assert (route, "depends_on", orders) in links
    assert (orders, "writes", "table:orders") in links
    assert (route, "calls", "external:Stripe") in links
    # The index file re-exports users too, but this route never asks for it.
    assert not any("users" in target for _, _, target in links)
    assert not any("not-a-route" in n.id for n in graph.nodes)


def test_routes_sharing_a_file_get_their_own_links(tmp_path: Path) -> None:
    graph = _project(
        tmp_path,
        {
            "schema.sql": "CREATE TABLE users (id int); CREATE TABLE orders (id int);",
            "api/services/mailer.py": "import resend\n\ndef send(to):\n    return resend.send(to)\n",
            "api/main.py": (
                "from fastapi import FastAPI\nfrom api.services import mailer\n\n"
                "def create_app():\n    app = FastAPI()\n\n"
                "    def find_user(db):\n        return db.execute('SELECT * FROM users')\n\n"
                "    @app.get('/me')\n    def me(db):\n        return find_user(db)\n\n"
                "    @app.post('/orders')\n    def order(db):\n        db.execute('INSERT OR IGNORE INTO orders VALUES (1)')\n"
                "        mailer.send('x')\n\n    return app\n"
            ),
        },
    )
    mailer = "service:api/services/mailer.py"
    assert {(k, t) for s, k, t in _links(graph) if s == "route:GET:/me"} == {("reads", "table:users")}
    assert {(k, t) for s, k, t in _links(graph) if s == "route:POST:/orders"} == {
        ("writes", "table:orders"),
        ("depends_on", mailer),
    }
    assert (mailer, "calls", "external:Resend") in _links(graph)


def test_http_clients_are_calls_not_routes(tmp_path: Path) -> None:
    graph = _project(
        tmp_path,
        {
            "server.js": "app.get('/api/items', (req, res) => { res.json([]) })\napp.set('x', 1)\n",
            "web/pages/Items.jsx": "export default function Items() { return axios.get('/api/items') }\n",
            "web/lib.js": "// app.get('/old', handler)\nexport const f = () => api.get('/api/missing')\n",
        },
    )
    assert [n.id for n in graph.nodes if n.kind == "route"] == ["route:GET:/api/items"]
    assert ("screen:/Items", "calls", "route:GET:/api/items") in _links(graph)


def test_other_languages(tmp_path: Path) -> None:
    graph = _project(
        tmp_path,
        {
            "go.mod": "module example.com/shop\n",
            "cmd/main.go": 'package main\nimport (\n  "example.com/shop/internal/orderservice"\n)\nfunc main() { mux.HandleFunc("GET /items", orderservice.List) }\n',
            "internal/orderservice/service.go": 'package orderservice\nimport "github.com/redis/go-redis/v9"\nfunc List() {}\n',
            "java/com/shop/ItemController.java": 'import com.shop.stock.StockService;\n@RequestMapping("/v1")\nclass ItemController { @GetMapping("/stock") void x() {} }\n',
            "java/com/shop/stock/StockService.java": "class StockService {}\n",
        },
    )
    links = _links(graph)
    assert ("route:GET:/items", "depends_on", "service:internal/orderservice/service.go") in links
    assert ("service:internal/orderservice/service.go", "calls", "external:Redis") in links
    assert ("route:GET:/v1/stock", "depends_on", "service:java/com/shop/stock/StockService.java") in links


def test_rust_modules(tmp_path: Path) -> None:
    files = {
        "src/main.rs": "mod linalg;\nmod solver;\nmod gen {\n    pub mod table;\n}\nuse crate::{\n    linalg::{self, ldl as factor},\n    solver::ipm::{Ipm, Status},\n};\n",
        "src/error.rs": "pub struct Error;\n",
        "src/linalg/mod.rs": "pub mod ldl;\npub(crate) mod error;\n",
        "src/linalg/error.rs": "use crate::Unknown;\n",
        "src/linalg/ldl.rs": "use super::error::Error;\n#[cfg(test)]\nmod tests {\n    use super::*;\n}\n",
        "src/solver.rs": "pub mod ipm;\nuse self::step::Step;\nuse crate::gen::table::Row;\n",
        "src/solver/ipm.rs": "use super::super::linalg::ldl;\nuse super::{step::Step, Settings};\npub use redis::{Client, Commands};\n",
        "src/solver/step.rs": "use super::super::super::nothing;\nuse crate::{;\n",
        "src/gen/table.rs": "pub struct Row;\n",
    }
    _project(tmp_path, files)
    facts, _ = scan(tmp_path, detect(tmp_path))
    assert {f: sorted(x.imports) for f, x in facts.items()} == {
        "src/main.rs": ["src/linalg/ldl.rs", "src/linalg/mod.rs", "src/solver.rs", "src/solver/ipm.rs"],
        "src/error.rs": [],
        "src/linalg/mod.rs": ["src/linalg/error.rs", "src/linalg/ldl.rs"],
        "src/linalg/error.rs": [],
        "src/linalg/ldl.rs": ["src/linalg/error.rs"],
        "src/solver.rs": ["src/gen/table.rs", "src/solver/ipm.rs", "src/solver/step.rs"],
        "src/solver/ipm.rs": ["src/linalg/ldl.rs", "src/solver.rs", "src/solver/step.rs"],
        "src/solver/step.rs": [],
        "src/gen/table.rs": [],
    }
    assert facts["src/solver/ipm.rs"].services == {"Redis"}


def test_rust_workspace(tmp_path: Path) -> None:
    files = {
        "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n\n[package]\nedition = "2021"\nname = "shop"\n',
        "crates/cone-math/Cargo.toml": '[package]\nname = "cone-math"\n\n[[bin]]\nname = "other"\n',
        "crates/cone-math/src/lib.rs": "pub mod soc;\n",
        "crates/cone-math/src/soc.rs": "pub fn project() {}\n",
        "src/lib.rs": "pub mod cart;\n",
        "src/cart.rs": "use cone_math::{soc::project, Cone};\nuse redis::Client;\nuse other::Thing;\n",
        "src/main.rs": "use shop::cart::Cart;\n",
    }
    _project(tmp_path, files)
    facts, _ = scan(tmp_path, detect(tmp_path))
    assert facts["src/cart.rs"].imports == {"crates/cone-math/src/lib.rs", "crates/cone-math/src/soc.rs"}
    assert facts["src/cart.rs"].services == {"Redis"}
    assert facts["src/main.rs"].imports == {"src/cart.rs"}


def test_a_few_plain_scripts_still_make_a_map(tmp_path: Path) -> None:
    graph = _project(tmp_path, {"run.py": "import steps\n\ndef main():\n    steps.go()\n", "steps.py": "def go():\n    pass\n"})
    assert ("service:run.py", "depends_on", "service:steps.py") in _links(graph)


def test_brief_stays_small_and_covers_every_route(tmp_path: Path) -> None:
    files = {
        f"src/app/api/{area}/r{i}/route.ts": f'import {{ x }} from "@/server/{area}-service";\nexport async function GET() {{}}\n'
        for area in ("billing", "users", "admin", "reports", "search")
        for i in range(80)
    }
    graph = _project(tmp_path, files)
    routes = [n for n in graph.nodes if n.kind == "route"]
    assert len(routes) <= 16
    assert sum(n.meta.get("count", 1) for n in routes) == 400
    assert len(skeleton_brief(graph)) / 4 < 800


def test_deps_reports_users_and_reach(tmp_path: Path) -> None:
    graph = _project(tmp_path, NEXT_APP)
    write_skeleton(graph, tmp_path / "okad-out")
    text = file_deps("components/Pay", tmp_path / "okad-out" / "deps.json")
    assert "used by (1): src/app/checkout/page.tsx" in text
    assert "can affect 1 files" in text
    assert reach("a", reverse({"b": ["a"], "a": ["b"]})) == {"b"}


def test_deps_knows_a_file_without_links(tmp_path: Path) -> None:
    write_skeleton(_project(tmp_path, {"alone.py": "x = 1\n"}), tmp_path / "okad-out")
    text = file_deps("alone.py", tmp_path / "okad-out" / "deps.json")
    assert text == "alone.py\nimports: none\nused by: none\na change here can affect 0 files"


def test_authored_nodes_survive_the_cap_and_inherit_links(tmp_path: Path) -> None:
    skeleton = _project(tmp_path, NEXT_APP)
    story = {
        "nodes": [
            {"id": f"svc:{i}", "label": f"Part {i}", "kind": "service", "layer": "application"} for i in range(58)
        ]
        + [{"id": "r", "label": "Place order", "kind": "route", "layer": "interface", "source": "./src/app/api/orders/[id]/route.ts:3"}],
        "edges": [{"source": "r", "target": "nowhere", "kind": "calls"}],
        "journeys": None,
    }
    graph = merge_story(skeleton, story)
    ids = {n.id for n in graph.nodes}
    assert len(ids) == 60 and {n["id"] for n in story["nodes"]} <= ids
    assert "route:POST:/api/orders/:id" not in ids
    assert ("r", "depends_on", "service:packages/data/src/orders.ts") in _links(graph)
    assert any("nowhere" in w for w in graph.meta["warnings"])


def test_answers_are_short_plain_text(tmp_path: Path) -> None:
    graph = _project(tmp_path, NEXT_APP)
    assert path_between("Checkout", "table:users", graph) == "Not in the map: table:users"
    chain = path_between("Checkout", "table:orders", graph)
    assert chain == "Checkout -calls-> POST /api/orders/:id -depends_on-> Orders -writes-> orders"
    answer = query("what does the checkout screen call?", graph)
    assert answer.startswith("Checkout (screen) @src/app/checkout/page.tsx")
    assert len(query("orders checkout api", graph, budget=40)) < 400
