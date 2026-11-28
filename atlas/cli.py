"""Command line: atlas crawl | report | gaps | apply | suggest."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from atlas import __version__
from atlas.apply import apply_updates, format_diff, plan_updates
from atlas.client import client_for_env
from atlas.config import ConfigError, environment, load_config, resolve_data_file
from atlas.crawl import Crawler
from atlas.metadata import graph_from_path, score_graph, write_gaps_csv
from atlas.report import render_html
from atlas.suggest import write_suggestions
from atlas.util import load_json


def _add_config(p: argparse.ArgumentParser) -> None:
    p.add_argument("-c", "--config", help="Path to config.yaml (defaults to config.yaml or config.example.yaml)")
    p.add_argument("-e", "--env", default="sample", help="Environment name in the config file (default: sample)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="atlas",
        description="Catalog ArcGIS Portal, ArcGIS Online, and ArcGIS Server metadata and dependencies.",
    )
    parser.add_argument("--version", action="version", version=f"metadata-atlas {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    crawl = sub.add_parser("crawl", help="Discover items and services (read-only) and write a graph")
    _add_config(crawl)
    crawl.add_argument("-o", "--out", default="out", help="Output directory")
    crawl.add_argument("--report", action="store_true", help="Also write report.html, gaps.csv, and suggestions.csv")
    crawl.add_argument("--prompt", action="store_true", help="Prompt for username/password if no env vars are set")

    report = sub.add_parser("report", help="Build a standalone HTML report from a graph.json")
    report.add_argument("-g", "--graph", required=True, help="Path to graph.json")
    report.add_argument("-o", "--out", default="out/report.html", help="HTML output path")

    gaps = sub.add_parser("gaps", help="Export a metadata gap CSV for review and editing")
    gaps.add_argument("-g", "--graph", required=True, help="Path to graph.json")
    gaps.add_argument("-o", "--out", default="out/gaps.csv", help="CSV output path")

    suggest = sub.add_parser("suggest", help="Draft purpose, source, tags, and summaries (review only)")
    suggest.add_argument("-g", "--graph", required=True, help="Path to graph.json")
    suggest.add_argument("-o", "--out", default="out/suggestions.csv", help="CSV output path")

    apply = sub.add_parser("apply", help="Write an edited gap CSV back to item info and metadata XML")
    _add_config(apply)
    apply.add_argument("--csv", required=True, help="Edited gaps.csv")
    apply.add_argument("--apply", action="store_true", help="Actually write. Without this flag, only a diff is shown.")
    apply.add_argument("--prompt", action="store_true", help="Prompt for credentials if needed")
    return parser


def _finalize(graph, env) -> None:
    from atlas.metadata import score_graph as _score

    life = resolve_data_file(env, "lifecycle", "data/lifecycle.yaml")
    reqs = resolve_data_file(env, "requirements", "data/enterprise_requirements.yaml")
    graph.finalize(lifecycle_path=life, requirements_path=reqs)
    _score(graph)


def cmd_crawl(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    env = environment(cfg, args.env)
    client = client_for_env(env, prompt=args.prompt)
    try:
        crawler = Crawler(client, env)
        graph = crawler.run()
        _finalize(graph, env)
    finally:
        client.close()
    out = Path(args.out)
    paths = graph.write(out)
    print(f"Wrote {paths['graph']}")
    print(f"Wrote {paths['nodes']}")
    print(f"Wrote {paths['edges']}")
    stats = graph.stats()
    print(
        f"Catalogued {stats['nodes']} nodes, {stats['edges']} edges, "
        f"{stats['broken_nodes']} broken nodes, {stats['pairing_flags']} pairing flags."
    )
    if args.report:
        score_graph(graph)
        render_html(graph, out / "report.html")
        write_gaps_csv(out / "gaps.csv", graph)
        write_suggestions(out / "suggestions.csv", graph)
        print(f"Wrote {out / 'report.html'}")
        print(f"Wrote {out / 'gaps.csv'}")
        print(f"Wrote {out / 'suggestions.csv'}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    graph = graph_from_path(Path(args.graph))
    # Re-run lifecycle rollup in case the JSON was produced without it.
    from atlas.lifecycle import load_lifecycle, load_requirements, rollup, flag_pairings

    rollup(graph.nodes, graph.edges, load_lifecycle())
    graph.pairing_flags = flag_pairings(graph.nodes, graph.edges, load_requirements())
    score_graph(graph)
    path = render_html(graph, Path(args.out))
    print(f"Wrote {path}")
    return 0


def cmd_gaps(args: argparse.Namespace) -> int:
    graph = graph_from_path(Path(args.graph))
    path = write_gaps_csv(Path(args.out), graph)
    missing = sum(1 for n in graph.nodes.values() if n.missing_fields)
    print(f"Wrote {path} ({missing} items have one or more missing fields)")
    return 0


def cmd_suggest(args: argparse.Namespace) -> int:
    graph = graph_from_path(Path(args.graph))
    path = write_suggestions(Path(args.out), graph)
    print(f"Wrote {path}")
    print("All suggestions are marked needs_review and are not written to Portal until atlas apply --apply.")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    plans = plan_updates(Path(args.csv))
    print(format_diff(plans))
    if not args.apply:
        return 0
    cfg = load_config(args.config)
    env = environment(cfg, args.env)
    if env.get("auth") == "anonymous":
        print("Refusing to apply writes against an anonymous / public sample environment.", file=sys.stderr)
        return 2
    client = client_for_env(env, prompt=args.prompt)
    try:
        results = apply_updates(plans, client, env["portal"], write=True)
    finally:
        client.close()
    errors = [r for r in results if r.get("status") == "error"]
    for r in results:
        print(f"{r['id']}: {r['status']}")
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.cmd == "crawl":
            return cmd_crawl(args)
        if args.cmd == "report":
            return cmd_report(args)
        if args.cmd == "gaps":
            return cmd_gaps(args)
        if args.cmd == "suggest":
            return cmd_suggest(args)
        if args.cmd == "apply":
            return cmd_apply(args)
        parser.error(f"unknown command {args.cmd}")
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
