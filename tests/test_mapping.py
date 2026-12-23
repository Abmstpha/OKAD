"""The skeleton must find real relationships, and only real ones."""

from __future__ import annotations

from pathlib import Path

import pytest

from okad.deps import reach, reverse, scan
from okad.detect import detect
from okad.extract import extract_skeleton, skeleton_brief, write_skeleton
from okad.merge import merge_story
from okad.model import StoryGraph
from okad.query import explain, file_deps, path_between, query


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


def test_axum_routes_have_their_own_facts(tmp_path: Path) -> None:
    graph = _project(
        tmp_path,
        {
            "schema.sql": "create table orders (id int);\ncreate table users (id int);\n",
            "src/main.rs": (
                "mod handlers;\nmod user_service;\nuse axum::{\n    routing::{get, post},\n    Router,\n};\n"
                "use handlers::orders;\nuse redis::Client as Cache;\n\n"
                "async fn health<S>(s: S)\nwhere\n    S: Send,\n{\n    Cache::open();\n}\n\n"
                "pub async fn users(_: Admin) {}\n\nstruct Admin;\nimpl<S> FromRequestParts<S> for Admin {\n"
                "    fn check() { crate::user_service::all() }\n}\n\n"
                "fn app() -> Router {\n    Router::new()\n"
                '        .route("/health", get(health))\n'
                '        // .route("/old", get(health))\n'
                '        .route(\n            "/orders/{id}",\n            get(orders::show).post(|| async { map.delete(1) }),\n        )\n'
                '        .route("/users", axum::routing::get(users))\n}\n'
            ),
            "src/handlers/mod.rs": "pub mod orders;\n",
            "src/handlers/orders.rs": 'pub async fn show() { sqlx::query("select * from orders") }\n',
            "src/user_service.rs": 'pub fn all() { sqlx::query("select * from users") }\n',
        },
    )
    links = {(s, t) for s, _, t in _links(graph) if s.startswith("route:")}
    assert links == {
        ("route:GET:/health", "external:Redis"),
        ("route:GET,POST:/orders/{id}", "service:src/handlers/orders.rs"),
        ("route:GET:/users", "service:src/user_service.rs"),
    }


def test_actix_resources_are_routes(tmp_path: Path) -> None:
    files = {
        "src/server.rs": (
            "use actix_web::{get, web, App};\nuse crate::order_service::list;\n\n"
            '#[get("/hello/{name}")]\n#[tracing::instrument]\npub(crate) async fn hello() {}\n\n'
            "fn config(cfg: &mut web::ServiceConfig) {\n"
            '    cfg.service(hello)\n        .route("/count", web::get().to(hello))\n'
            '        .service(web::resource("/orders").route(web::get().to(list)).route(web::post().to(hello)))\n'
            '        .service(web::resource("/any").to(hello))\n'
            '        .service(web::resource("/unknown").to(made_by_a_macro));\n}\n'
        ),
        "src/order_service.rs": "pub async fn list() {}\n",
    }
    graph = _project(tmp_path, files)
    assert sorted(n.id for n in graph.nodes if n.kind == "route") == [
        "route:/any",
        "route:/unknown",
        "route:GET,POST:/orders",
        "route:GET:/count",
        "route:GET:/hello/{name}",
    ]
    # A handler that is not found keeps the links of its file.
    assert _links(graph) == {
        ("route:GET,POST:/orders", "depends_on", "service:src/order_service.rs"),
        ("route:/unknown", "depends_on", "service:src/order_service.rs"),
    }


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


def _interface(graph: StoryGraph) -> list[str]:
    return sorted(n.id for n in graph.nodes if n.layer == "interface")


def test_cpp_library_starts_at_programs_and_public_headers(tmp_path: Path) -> None:
    main = '#include "lp/solver.hpp"\nint main(int argc, char** argv) { return solve(); }\n'
    aside = ("examples/a.cpp", "tools/lp_test.cpp", "extern/zip/zip.c", "bench/run.cpp", "Tutorial/main.cpp")
    files = {
        "include/lp/solver.hpp": "#pragma once\nint solve();\n",
        "include/lp/solver-inl.hpp": "inline int twice(int x) { return 2 * x; }\n",
        "include/lp/detail/bits.hpp": "inline int bits(int x) { return x; }\n",
        "src/solver.cpp": '#include "lp/solver.hpp"\n#include "kkt.h"\n#include <sqlite3.h>\nint solve() { return factor(); }\n',
        "src/kkt.h": "int factor();\n",
        "src/kkt.cpp": '#include "kkt.h"\nint factor() { return 0; }\n',
        "src/presolve.cpp": '#include "kkt.h"\nint presolve() { return factor(); }\n',
        "tools/lpsolve.cc": main,
        **dict.fromkeys(aside, main),
    }
    graph = _project(tmp_path, files)
    solver = "module:include/lp/solver.hpp"
    assert _interface(graph) == [solver, "route:CLI:/lpsolve"]
    assert _links(graph) == {
        ("route:CLI:/lpsolve", "depends_on", solver),
        (solver, "depends_on", "service:src/kkt.cpp"),
        (solver, "calls", "external:SQLite"),
    }


def test_rust_library_starts_at_public_modules(tmp_path: Path) -> None:
    files = {
        "Cargo.toml": '[package]\nname = "lp"\n',
        "src/lib.rs": "pub mod cone;\nmod kkt;\nmod solver;\npub use crate::solver::{Solver, Status as Outcome};\nuse kkt::factor;\n",
        "src/bin/lpsolve.rs": "use lp::Solver;\nfn main() {}\n",
        "src/cone.rs": "pub fn project() {}\n",
        "src/kkt.rs": "pub fn factor() {}\n",
        "src/solver.rs": "use crate::kkt::factor;\npub struct Solver;\npub fn solve() {}\n",
        "examples/small.rs": "use lp::Solver;\nfn main() {}\n",
    }
    graph = _project(tmp_path, files)
    assert _interface(graph) == ["module:src/cone.rs", "module:src/solver.rs", "route:CLI:/lpsolve"]
    assert {("route:CLI:/lpsolve", "depends_on", "module:src/solver.rs")} <= _links(graph)


def test_package_front_files_name_the_public_modules(tmp_path: Path) -> None:
    files = {
        "py/lp/__init__.py": "from .solver import solve\nfrom .io import *\n",
        "py/lp/solver.py": "from lp._kkt import factor\ndef solve(): pass\n",
        "py/lp/_kkt.py": "def factor(): pass\n",
        "py/lp/io/__init__.py": "from .mps import read\n",
        "py/lp/io/mps.py": "def read(): pass\n",
        "js/package.json": '{"name": "lp"}',
        "js/src/index.ts": 'export { solve } from "./solve";\n',
        "js/src/solve.ts": 'import { tidy } from "./text";\nexport function solve() {}\n',
        "js/src/text/index.ts": 'export * from "./tidy";\n',
        "js/src/text/tidy.ts": "export function tidy() {}\n",
    }
    graph = _project(tmp_path, files)
    assert _interface(graph) == ["module:js/src/solve.ts", "module:py/lp/io/__init__.py", "module:py/lp/solver.py"]


def test_commands_of_tests_and_examples_are_left_out(tmp_path: Path) -> None:
    command = '@cli.command("{}")\ndef run(): pass\n'
    kept = ("internal/cli.py", "test-runner/cli.py", "contest/latest.py", "bench.py")
    aside = ("examples/cli.py", "lp_examples/cli.py", "Demo/cli.py", "tools/lp_bench.py")
    graph = _project(tmp_path, {f: command.format(f"c{i}") for i, f in enumerate((*kept, *aside))})
    assert _interface(graph) == [f"route:CLI:/c{i}" for i in range(len(kept))]


def test_an_app_keeps_its_routes_as_the_way_in(tmp_path: Path) -> None:
    files = {
        "shop/__init__.py": "from .cart import total\n",
        "shop/cart.py": "def total(): pass\n",
        "shop/api.py": 'from shop.cart import total\n@app.get("/total")\ndef show(): return total()\n',
    }
    assert _interface(_project(tmp_path, files)) == ["route:GET:/total"]


CPP_APP = {
    "src/main.cpp": '#include "shop/order_service.h"\n#include <vector>\nint main(int argc, char** argv) { return run(); }\n',
    "include/shop/order_service.h": "#pragma once\nint run();\n",
    "src/order_service.cpp": (
        '#include "shop/order_service.h"\n#include <shop/order_repository.hpp>\n#include <curl/curl.h>\n#include "motor.h"\n'
        "int run() {\n  return save();\n}\n"
    ),
    "include/shop/order_repository.hpp": "#pragma once\nint save();\n",
    "src/order_repository.cpp": (
        '#include "shop/order_repository.hpp"\n#include <sqlite3.h>\n#include <string.h>\n'
        'const char* DDL = "create table orders (id int)";\nint save() { return exec("insert into orders values (1)"); }\n'
    ),
    "src/string.h": "int not_the_system_header();\n",
    "src/api.cpp": (
        '#include "shop/order_service.h"\n'
        'void routes() {\n  CROW_ROUTE(app, "/orders/<int>")([](int id) { return run(); });\n  svr.Get("/health", ok);\n}\n'
    ),
    "include/shop/money.h": "#pragma once\ninline int cents(int x) { return x * 100; }\n",
    "src/money.cpp": '#include "shop/money.h"\n',
    "src/tax.cpp": '#include <money.h>\nint tax(int x) { return cents(x); }\n',
    "tests/order_test.cpp": '#include "shop/order_service.h"\nint main() { return 0; }\n',
}


def test_cpp_includes_reach_the_code_behind_the_header(tmp_path: Path) -> None:
    graph = _project(tmp_path, CPP_APP)
    links = _links(graph)
    orders, store = "service:src/order_service.cpp", "store:src/order_repository.cpp"
    assert ("route:CLI:/main", "depends_on", orders) in links
    assert ("route:GET:/orders/<int>", "depends_on", orders) in links
    assert ("route:GET:/health", "depends_on", orders) in links
    assert (orders, "depends_on", store) in links
    assert (store, "writes", "table:orders") in links
    assert (store, "calls", "external:SQLite") in links
    assert (orders, "calls", "external:HTTP (libcurl)") in links
    # A header and its source are one part, and "motor.h" is not the Python MongoDB driver.
    ids = {n.id for n in graph.nodes}
    assert not any(i.endswith(".hpp") or "MongoDB" in i for i in ids)
    # Here the header holds the code and its source file only includes it.
    assert "service:include/shop/money.h" in ids
    files = graph.meta["files"]
    assert files["src/order_repository.cpp"] == ["include/shop/order_repository.hpp"]  # <string.h> is the system one
    assert "include/shop/money.h" in files["src/tax.cpp"]
    assert "tests/order_test.cpp" not in files


RUST_APP = {
    "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n',
    "crates/api/Cargo.toml": '[package]\nauthors = ["a"]\nname = "shop-api"\n',
    "crates/core/Cargo.toml": '[package]\nname = "shop-core"\n',
    "crates/api/src/main.rs": "mod http;\nmod db;\nuse db::Pool;\npub async fn main() { crate::http::serve(); }\n",
    "crates/api/src/http/mod.rs": (
        "mod orders;\npub fn serve() -> Router {\n    Router::new()\n"
        '        .route("/orders", get(orders::list).post(orders::create))\n'
        '        .route(\n            "/health",\n            get(health),\n        )\n}\n'
    ),
    "crates/api/src/http/orders.rs": (
        "use crate::{db::{self, Pool}, http::serve};\nuse shop_core::{\n    pricing::Price as P,\n    Order,\n};\n"
        "// use crate::unused;\npub fn list(p: Pool) {}\n"
    ),
    "crates/api/src/unused.rs": "pub fn nothing() {}\n",
    "crates/api/src/db/mod.rs": "mod migrate;\npub struct Pool;\nconst HELP: &str = \"\nfn main() {}\";\npub fn pool() { tokio_postgres::connect(\"x\"); }\n",
    "crates/api/src/db/migrate.rs": "use super::pool;\nuse crate::Pool;\npub fn run() { pool(); }\n",
    "crates/core/src/lib.rs": "pub mod order;\npub mod pricing;\npub use order::Order;\n",
    "crates/core/src/order.rs": "pub struct Order;\nimpl Order { pub fn total(&self) { super::pricing::sum() } }\n",
    "crates/core/src/pricing.rs": "pub struct Price;\npub fn sum() {}\n",
    "crates/api/src/bin/actix.rs": '#[get("/ping")]\nasync fn ping() {}\n',
}


def test_super_inside_an_inline_rust_module_is_the_same_file(tmp_path: Path) -> None:
    files = {
        "src/lib.rs": "mod solver;\nmod error;\n",
        "src/main.rs": "fn main() {}\nmod tests {\n    use super::*;\n}\n",
        "src/error.rs": "pub struct Error;\n",
        "src/solver/mod.rs": "mod ldl;\nmod step;\nmod dense;\npub struct Settings;\n",
        "src/solver/ldl.rs": (
            "pub fn factor() {}\n\n#[cfg(test)]\nmod tests {\n    use super::*;\n\n    mod deep {\n"
            "        use super::super::factor;\n        fn t() { super::super::factor() }\n    }\n}\n"
        ),
        "src/solver/step.rs": "pub fn go() {\n    use super::Settings;\n}\n",
        "src/solver/dense.rs": "mod tests {\n    use super::super::step::go;\n}\n\nuse super::ldl::factor;\n",
    }
    found = _project(tmp_path, files).meta["files"]
    assert found["src/main.rs"] == []
    assert found["src/solver/ldl.rs"] == []
    # Real links to the parent and its modules stay, inside a function and after an inline module too.
    assert found["src/solver/step.rs"] == ["src/solver/mod.rs"]
    assert found["src/solver/dense.rs"] == ["src/solver/ldl.rs", "src/solver/step.rs"]


@pytest.mark.parametrize(
    ("code", "expect"),
    [
        ("#[cfg(test)] mod tests {\n    use super::*;\n}\n", []),
        ("mod tests\n{\n    use super::*;\n}\n", []),
        ("mod tests { fn t() { super::go() } }\n", []),
        ("mod tests {\nuse super::*;\nfn t() {\n}\nuse super::*;\n}\n", []),
        ("mod tests {\n    use super::{x, super::b::go};\n}\n", ["src/p/b.rs"]),
        ("mod tests {\n    use super::{\n        x,\n        super::b::go,\n    };\n}\n", ["src/p/b.rs"]),
        ("mod tests {\n    const A: &str = \"}//\";\n    const B: char = '}';\n    // }\n    use super::*;\n}\n", []),
        ("mod tests {\n    const A: &str = r#\"{\"{\"#;\n    const B: char = '\\'';\n}\nuse super::S;\n", ["src/p/mod.rs"]),
        ("fn f<'a>(x: &'a str) {\n    super::b::go()\n}\n", ["src/p/b.rs"]),
    ],
    ids=["attribute", "brace below", "one line", "not indented", "group", "long group", "strings", "raw string", "function"],
)
def test_super_in_any_layout(tmp_path: Path, code: str, expect: list[str]) -> None:
    files = {"src/lib.rs": "mod p;\n", "src/p/mod.rs": "mod a;\nmod b;\npub struct S;\n", "src/p/b.rs": "pub fn go() {}\n"}
    assert _project(tmp_path, {**files, "src/p/a.rs": code}).meta["files"]["src/p/a.rs"] == expect


def test_rust_modules_crates_and_routes(tmp_path: Path) -> None:
    graph = _project(tmp_path, RUST_APP)
    files, api, core = graph.meta["files"], "crates/api/src", "crates/core/src"
    assert files[f"{api}/main.rs"] == [f"{api}/db/mod.rs", f"{api}/http/mod.rs"]
    assert files[f"{api}/http/mod.rs"] == [f"{api}/http/orders.rs"]
    # `Order` is found in the file that defines it, not in the lib.rs that re-exports it.
    assert files[f"{api}/http/orders.rs"] == [
        f"{api}/db/mod.rs", f"{api}/http/mod.rs", f"{core}/order.rs", f"{core}/pricing.rs",
    ]  # fmt: skip
    assert files[f"{api}/db/migrate.rs"] == [f"{api}/db/mod.rs"]
    assert files[f"{core}/order.rs"] == [f"{core}/pricing.rs"]
    ids = {n.id for n in graph.nodes}
    assert {"route:GET,POST:/orders", "route:GET:/health", "route:GET:/ping", "route:CLI:/api", "external:PostgreSQL"} <= ids
    assert not any("CLI" in i and "db" in i for i in ids)


SHOP_MIGRATIONS = {
    "db/migrations/0001_first.sql": "create table orders (id int);\ncreate table coupons (id int);\ncreate table carts (id int);\n",
    "db/migrations/0002_no_coupons.sql": 'DROP TABLE IF EXISTS "coupons" CASCADE;\ndrop table shop.carts, shop.baskets;\n',
    "src/app/api/orders/route.ts": "export async function GET() { return sql`select * from orders` }\n",
    "src/app/api/coupons/route.ts": "export async function GET() { return sql`select * from coupons` }\n",
}


def test_a_dropped_table_is_no_longer_a_table(tmp_path: Path) -> None:
    graph = _project(tmp_path, SHOP_MIGRATIONS)
    assert graph.meta["tables"] == 1
    assert [n.id for n in graph.nodes if n.kind == "entity"] == ["table:orders"]


@pytest.mark.parametrize(
    "later",
    [
        {"db/migrations/0003_coupons_again.sql": "create table coupons (id int, code text);\n"},
        {"db/migrations/0002_no_coupons.sql": "drop table if exists coupons;\ncreate table coupons (id int);\n"},
        {"db/migrations/0002_no_coupons.sql": "create table gifts (id int);\n-- +goose Down\ndrop table coupons;\n"},
        {"db/migrations/0002_no_coupons.sql": "", "db/migrations/0001_first.down.sql": "drop table coupons;\n"},
        {"db/migrations/0002_no_coupons.sql": "", "db/migrations/0001_first_rollback.sql": "drop table coupons;\n"},
        {"db/migrations/0002_no_coupons.sql": "-- drop table coupons;\n"},
    ],
    ids=["made again", "replaced in one file", "down section", "down file", "rollback file", "comment"],
)
def test_a_table_that_is_made_again_or_only_dropped_on_the_way_down_stays(tmp_path: Path, later: dict[str, str]) -> None:
    graph = _project(tmp_path, {**SHOP_MIGRATIONS, **later})
    assert "table:coupons" in {n.id for n in graph.nodes}


SHOP_WITH_TOOLING = {
    "src/app/api/orders/route.ts": 'import { all } from "../../../orders/repository";\nexport async function GET() { return all() }\n',
    "src/orders/repository.ts": "export const all = () => []\n",
    # Tooling with its own database helper, used by more files than the store of the app.
    "tools/database.ts": 'import pg from "pg";\nexport const connect = () => new pg.Pool()\n',
    **{f"tools/task{i}.ts": 'import { connect } from "./database";\nexport const run = () => connect()\n' for i in range(9)},
}


def _stores(graph: StoryGraph) -> list[str]:
    return sorted(n.id for n in graph.nodes if n.kind == "store")


def test_a_database_helper_that_only_tooling_uses_is_not_a_store(tmp_path: Path) -> None:
    assert _stores(_project(tmp_path, SHOP_WITH_TOOLING)) == ["store:src/orders/repository.ts"]


def test_a_tooling_store_stays_when_the_app_uses_it_or_has_no_way_in(tmp_path: Path) -> None:
    used = 'import { connect } from "../../../../tools/database";\nexport async function GET() { return connect() }\n'
    graph = _project(tmp_path / "used", {**SHOP_WITH_TOOLING, "src/app/api/stock/route.ts": used})
    assert "store:tools/database.ts" in _stores(graph)
    only_tools = {rel: text for rel, text in SHOP_WITH_TOOLING.items() if rel.startswith("tools/")}
    assert _stores(_project(tmp_path / "plain", only_tools)) == ["store:tools/database.ts"]
    # A worker is part of the app even when no route calls it.
    worker = {"worker/database.ts": SHOP_WITH_TOOLING["tools/database.ts"], "worker/main.ts": 'import { connect } from "./database";\nexport const run = () => connect()\n'}
    assert "store:worker/database.ts" in _stores(_project(tmp_path / "worker", {**SHOP_WITH_TOOLING, **worker}))


def _big_shop(tmp_path: Path) -> StoryGraph:
    files = {
        f"src/app/api/{area}/{name}/route.ts": "export async function GET() {}\n"
        for area in ("orders", "carts", "stock", "coupons", "refunds", "reviews")
        for name in ("list", "one", "count", "export", "search", "archive", "empty")
    }
    files["src/app/api/carts/empty/route.ts"] = "export async function POST() {}\nexport async function DELETE() {}\n"
    return _project(tmp_path, files)


def test_a_group_still_names_every_route_inside_it(tmp_path: Path) -> None:
    graph = _big_shop(tmp_path)
    groups = [n for n in graph.nodes if n.kind == "route" and "count" in n.meta]
    assert groups and all(len(n.meta["paths"]) == n.meta["count"] for n in groups)
    carts = next(n for n in groups if n.meta["path"] == "/api/carts/*")
    assert "POST,DELETE /api/carts/empty" in carts.meta["paths"]
    # The brief for the model stays one line per group.
    assert "/api/carts/empty" not in skeleton_brief(graph)


def test_one_route_of_a_group_can_be_asked_for(tmp_path: Path) -> None:
    skeleton = _big_shop(tmp_path)
    renamed = {"id": "route:/api/carts/*", "label": "Cart routes", "kind": "route", "layer": "interface"}
    for graph in (skeleton, merge_story(skeleton, {"nodes": [renamed]})):
        answer = explain("/api/carts/empty", graph)
        assert answer.splitlines()[0].startswith(("/api/carts/* (7 routes)", "Cart routes"))
        assert "  holds: GET /api/carts/archive, GET /api/carts/count, POST,DELETE /api/carts/empty, GET /api/carts/export," in answer
        assert "/api/carts/empty" in query("which route can empty something?", graph)
    many = {f"src/app/api/big/r{i}/route.ts": "export async function GET() {}\n" for i in range(40)}
    assert "GET /api/big/r27, GET /api/big/r28 +18\n" in query("big", _project(tmp_path / "many", {**NEXT_APP, **many}))
    assert "holds" not in explain("orders", _project(tmp_path / "small", NEXT_APP))


ORDERS_AND_USERS = "create table orders (id int);\ncreate table users (id int);\n"


@pytest.mark.parametrize(
    ("files", "expect"),
    [
        ({"db/2.sql": 'CREATE TABLE "new_users" (id int);\nDROP TABLE "users";\nALTER TABLE "new_users" RENAME TO "users";\n'}, ["orders", "users"]),
        ({"src/schema.ts": 'export const users = sqliteTable("users", {});\n', "db/2.sql": "DROP TABLE `users`;\n"}, ["orders", "users"]),
        ({"scripts/reset.sql": "drop table orders;\ndrop table users;\n"}, ["orders", "users"]),
        ({"db/reset.sql": "drop table orders;\ndrop table users;\n"}, ["orders", "users"]),
        ({"db/down/2.sql": "drop table users;\ncreate table old (id int);\n"}, ["orders", "users"]),
        ({"db/2.sql": "insert into notes values ('/*');\ncreate table carts (id int);\ninsert into notes values ('*/');\n"}, ["carts", "orders", "users"]),
        ({"db/2.sql": "comment on table orders is 'never; drop table users';\n"}, ["orders", "users"]),
        ({"db/2_carts.sql": "create table carts (id int);\n", "db/10_no_carts.sql": "drop table carts"}, ["orders", "users"]),
        ({"db/2.sql": "drop table users\ngo\ncreate table carts (id int)\n"}, ["carts", "orders"]),
        ({"db/2/migration.sql": "create table carts (id int);\n", "db/3/migration.sql": 'DROP TABLE "carts";\n'}, ["orders", "users"]),
    ],
    ids=["rebuilt", "in code", "script", "reset", "down folder", "text", "drop in text", "numbers", "no semicolon", "step folders"],
)
def test_tables_after_all_migrations(tmp_path: Path, files: dict[str, str], expect: list[str]) -> None:
    for rel, text in {"db/1.sql": ORDERS_AND_USERS, **files}.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    assert sorted(scan(tmp_path, detect(tmp_path))[1].values()) == expect


# A shop whose pages never write "/api": one helper adds it to every call.
SHOP_HELPER = {
    "src/lib/shop-api.ts": (
        "export const shopApi = async <T,>(verb: string, url: string, sent?: object): Promise<T> =>\n"
        "  (await fetch(`/api${url}`, { method: verb, body: JSON.stringify(sent) })).json();\n"
    ),
    "src/app/cart/page.tsx": (
        'import { shopApi } from "@/lib/shop-api";\n'
        "export default function Page() {\n"
        '  const add = () => shopApi<Cart>("POST", "/carts", { item });\n'
        "  const empty = () => shopApi('DELETE', `/carts/${cart.id}/items?all=${yes}`);\n"
        '  const price = () => shopApi<Map<string, Price[]>>(\n    "GET",\n    "/prices",\n  );\n'
        "  return <Cart add={add} empty={empty} price={price} />\n}\n"
    ),
    "src/app/api/carts/route.ts": "export async function POST() {}\n",
    "src/app/api/carts/[id]/items/route.ts": "export async function DELETE() {}\n",
    "src/app/api/prices/route.ts": "export async function GET() {}\n",
    "src/app/api/stock/route.ts": "export async function GET() {}\n",
}


OLD_HELPER = "export const old = (path: string) => fetch(`/v1${path}`);\n"


def _calls(graph: StoryGraph, source: str = "screen:/cart") -> list[str]:
    return sorted(target for start, kind, target in _links(graph) if start == source and kind == "calls")


def test_calls_through_a_helper_that_adds_the_prefix_reach_their_routes(tmp_path: Path) -> None:
    graph = _project(tmp_path, SHOP_HELPER)
    assert _calls(graph) == ["route:DELETE:/api/carts/:id/items", "route:GET:/api/prices", "route:POST:/api/carts"]


def test_a_client_with_a_base_url_reaches_its_routes(tmp_path: Path) -> None:
    files = {
        **SHOP_HELPER,
        "src/lib/shop-api.ts": 'export const client = axios.create({ baseURL: "/api" });\n',
        "src/app/cart/page.tsx": (
            'import { client } from "@/lib/shop-api";\n'
            'export default function Page() { return <Cart add={() => client.post("/carts")} stock={() => client.get(`/stock`)} /> }\n'
        ),
    }
    assert _calls(_project(tmp_path, files)) == ["route:GET:/api/stock", "route:POST:/api/carts"]


@pytest.mark.parametrize(
    "change",
    [
        {"src/lib/shop-api.ts": "export const shopApi = (verb: string, url: string) => fetch(url, { method: verb });\n"},
        {"src/app/cart/page.tsx": 'export default function Page() { return <Cart add={() => log("POST", "/carts")} /> }\n'},
        {"src/app/cart/page.tsx": 'export default function Page() { return <Cart add={() => shopApi("POST", "/coupons")} /> }\n'},
        {"src/app/cart/page.tsx": 'export default function Page() { return <Cart add={() => shopApi("POST", path)} /> }\n'},
        {"src/app/cart/page.tsx": 'export default function Page() { return <Cart add={() => shopApi("POST", "https://pay.example/carts")} /> }\n'},
        {"src/app/cart/page.tsx": 'export default function Page() { return <Cart add={() => fetch("/carts")} /> }\n'},
        {
            "src/lib/shop-api.ts": SHOP_HELPER["src/lib/shop-api.ts"] + OLD_HELPER,
            "src/app/v1/carts/route.ts": "export async function POST() {}\n",
        },
    ],
    ids=["no prefix anywhere", "not a client", "no such route", "path in a variable", "another site", "plain fetch", "two prefixes fit"],
)
def test_a_call_is_not_linked_on_a_guess(tmp_path: Path, change: dict[str, str]) -> None:
    graph = _project(tmp_path, {**SHOP_HELPER, **change})
    assert not [target for target in _calls(graph) if target.endswith("/carts")]


def test_the_base_of_a_helper_the_page_does_not_use_is_ignored(tmp_path: Path) -> None:
    old = {"src/lib/old.ts": OLD_HELPER, "src/app/v1/carts/route.ts": "export async function POST() {}\n"}
    assert "route:POST:/api/carts" in _calls(_project(tmp_path, {**SHOP_HELPER, **old}))


PAY_PAGE = 'import { pay } from "@/lib/pay";\nexport default function Page() { return <Pay go={pay} /> }\n'


@pytest.mark.parametrize(
    "pay",
    [
        "const payApi = (verb: string, path: string) => fetch(`https://pay.example${path}`, { method: verb });\n"
        'export const pay = () => payApi("POST", "/carts");\n',
        'const client = axios.create({ baseURL: "https://pay.example" });\nexport const pay = () => client.post("/carts");\n',
        'const http = axios.create({ baseURL: process.env.PAY_URL });\nexport const pay = () => http.post("/carts");\n',
        'import { user } from "./session";\nexport const pay = () => payClient.post("/carts", user);\n',
    ],
    ids=["own helper", "other site", "environment", "helper further away"],
)
def test_a_client_that_does_not_use_the_helper_gets_no_base(tmp_path: Path, pay: str) -> None:
    session = 'import { shopApi } from "./shop-api";\nexport const user = () => shopApi("GET", "/stock");\n'
    graph = _project(tmp_path, {**SHOP_HELPER, "src/app/pay/page.tsx": PAY_PAGE, "src/lib/pay.ts": pay, "src/lib/session.ts": session})
    assert "route:POST:/api/carts" not in _calls(graph, "screen:/pay")
    assert "route:POST:/api/carts" in _calls(graph)


@pytest.mark.parametrize("index", ['export * from "./shop-api";\n', 'export { shopApi } from "./shop-api";\n'])
def test_the_helper_can_come_through_an_index_file(tmp_path: Path, index: str) -> None:
    pay = 'import { shopApi } from "@/lib";\nexport const pay = () => shopApi("POST", "/carts");\n'
    graph = _project(tmp_path, {**SHOP_HELPER, "src/app/pay/page.tsx": PAY_PAGE, "src/lib/pay.ts": pay, "src/lib/index.ts": index})
    assert _calls(graph, "screen:/pay") == ["route:POST:/api/carts"]


def test_a_path_written_in_full_still_wins(tmp_path: Path) -> None:
    page = 'export default function Page() { return <Cart add={() => shopApi("POST", "/api/carts")} /> }\n'
    assert _calls(_project(tmp_path, {**SHOP_HELPER, "src/app/cart/page.tsx": page})) == ["route:POST:/api/carts"]
