"""CLI entry point for the Autonomous Lead Enrichment Agent.

Usage:
    python main.py
    python main.py postman.com supabase.com vapi.ai
    python main.py --domains postman.com,vapi.ai --output-json output.json
"""

import argparse
import logging
import sys

from dotenv import load_dotenv

from src.pipeline import main as run_main

DEFAULT_DOMAINS = ["postman.com", "supabase.com", "vapi.ai"]


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="lead-enrichment-agent",
        description="Crawl company websites and extract structured "
                    "lead intelligence as JSON and CSV.",
    )
    parser.add_argument(
        "domains", nargs="*",
        help="Domains to enrich (default: postman.com supabase.com vapi.ai)",
    )
    parser.add_argument(
        "--domains", dest="domains_csv", default=None,
        help="Comma-separated domains, for example postman.com,vapi.ai",
    )
    parser.add_argument("--output-json", default="output.json")
    parser.add_argument("--output-csv", default="output.csv")
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser


def cli(argv: list[str] | None = None) -> int:
    """Parse arguments, configure logging, and run the pipeline."""
    load_dotenv()
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    domains = list(args.domains)
    if args.domains_csv:
        domains.extend(part.strip() for part in args.domains_csv.split(",") if part.strip())
    if not domains:
        domains = DEFAULT_DOMAINS
    run_main(domains, args.output_json, args.output_csv)
    return 0


if __name__ == "__main__":
    sys.exit(cli())
