"""Parse a TXT file of user agent strings into structured, reusable data.

Usage:
    python parse_user_agents.py agents.txt
    python parse_user_agents.py agents.txt --flags is_mobile,is_tablet --match any
    python parse_user_agents.py agents.txt --flags all --match all
    python parse_user_agents.py agents.txt --flags none
    python parse_user_agents.py agents.txt --flags "is_pc,!is_bot" --json out.json

Requires: pip install user-agents
"""

import argparse
import csv
import json
import sys
from pathlib import Path

from user_agents import parse as parse_ua

BOOLEAN_FIELDS = ["is_mobile", "is_tablet", "is_pc", "is_touch_capable", "is_bot"]

FIELDNAMES = [
    "line_number",
    "user_agent",
    "browser_family",
    "browser_version",
    "os_family",
    "os_version",
    "device_family",
    "device_brand",
    "device_model",
] + BOOLEAN_FIELDS


def parse_file(path, dedupe=False):
    """Return a list of dicts, one per non-blank user agent line in *path*."""
    records = []
    seen = set()

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            ua_string = raw.strip()
            if not ua_string or ua_string.startswith("#"):
                continue
            if dedupe:
                if ua_string in seen:
                    continue
                seen.add(ua_string)

            ua = parse_ua(ua_string)
            records.append(
                {
                    "line_number": line_number,
                    "user_agent": ua_string,
                    "browser_family": ua.browser.family,
                    "browser_version": ua.browser.version_string,
                    "os_family": ua.os.family,
                    "os_version": ua.os.version_string,
                    "device_family": ua.device.family,
                    "device_brand": ua.device.brand,
                    "device_model": ua.device.model,
                    "is_mobile": ua.is_mobile,
                    "is_tablet": ua.is_tablet,
                    "is_pc": ua.is_pc,
                    "is_touch_capable": ua.is_touch_capable,
                    "is_bot": ua.is_bot,
                }
            )

    return records


def build_flag_filters(spec):
    """Turn a flag spec string into {field: expected_bool}.

    Accepts 'all', 'none'/'' or a comma list such as 'is_mobile,!is_bot'.
    A leading '!' or '-' means the field must be False.
    """
    if spec is None:
        return {}

    spec = spec.strip().lower()
    if spec in ("", "none"):
        return {}
    if spec == "all":
        return {field: True for field in BOOLEAN_FIELDS}

    filters = {}
    for token in spec.replace(" ", "").split(","):
        if not token:
            continue
        expected = True
        if token[0] in "!-":
            expected = False
            token = token[1:]
        if token not in BOOLEAN_FIELDS:
            raise ValueError(
                "unknown flag '{}' (choose from: {}, all, none)".format(
                    token, ", ".join(BOOLEAN_FIELDS)
                )
            )
        filters[token] = expected
    return filters


def prompt_for_flags():
    """Interactively ask which boolean flags to filter on."""
    if not sys.stdin.isatty():
        return {}

    print("Available boolean flags:")
    for index, field in enumerate(BOOLEAN_FIELDS, start=1):
        print("  {}. {}".format(index, field))
    print("Enter names or numbers separated by commas, 'all', or leave blank for none.")
    print("Prefix with '!' to require False (e.g. !is_bot).")

    raw = input("Flags: ").strip()
    if not raw:
        return {}

    normalized = []
    for token in raw.replace(" ", "").split(","):
        if not token:
            continue
        negate = ""
        if token[0] in "!-":
            negate, token = "!", token[1:]
        if token.isdigit():
            index = int(token)
            if not 1 <= index <= len(BOOLEAN_FIELDS):
                raise ValueError("flag number out of range: {}".format(index))
            token = BOOLEAN_FIELDS[index - 1]
        normalized.append(negate + token)

    return build_flag_filters(",".join(normalized) or "none")


def apply_flag_filters(records, filters, match="all"):
    """Filter *records* by {field: expected_bool}; match 'all' or 'any'."""
    if not filters:
        return list(records)

    test = all if match == "all" else any
    return [
        record
        for record in records
        if test(bool(record[field]) == expected for field, expected in filters.items())
    ]


def summarize(records, key):
    """Count occurrences of *key* across *records*, most common first."""
    counts = {}
    for record in records:
        value = record.get(key) or "Unknown"
        counts[value] = counts.get(value, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def write_json(records, path):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(records, handle, indent=2)


def write_csv(records, path):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(records)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Parse user agent strings from a TXT file.")
    parser.add_argument("input", type=Path, help="Path to the TXT file (one user agent per line).")
    parser.add_argument(
        "--flags",
        help=(
            "Boolean flags to filter on: comma list of {}, or 'all' / 'none'. "
            "Prefix a name with '!' to require False. Omit to be prompted.".format(
                ", ".join(BOOLEAN_FIELDS)
            )
        ),
    )
    parser.add_argument(
        "--match",
        choices=("all", "any"),
        default="all",
        help="Require all selected flags to match (default) or any of them.",
    )
    parser.add_argument("--json", type=Path, help="Optional path to write parsed records as JSON.")
    parser.add_argument("--csv", type=Path, help="Optional path to write parsed records as CSV.")
    parser.add_argument("--dedupe", action="store_true", help="Skip duplicate user agent strings.")
    parser.add_argument("--no-prompt", action="store_true", help="Never prompt; no flag filtering.")
    parser.add_argument("--quiet", action="store_true", help="Suppress the console summary.")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        parser.error("input file not found: {}".format(args.input))

    try:
        if args.flags is not None:
            filters = build_flag_filters(args.flags)
        elif args.no_prompt:
            filters = {}
        else:
            filters = prompt_for_flags()
    except ValueError as error:
        parser.error(str(error))

    all_agents = parse_file(args.input, dedupe=args.dedupe)
    parsed_agents = apply_flag_filters(all_agents, filters, match=args.match)

    if args.json:
        write_json(parsed_agents, args.json)
    if args.csv:
        write_csv(parsed_agents, args.csv)

    if not args.quiet:
        if filters:
            described = ", ".join(
                "{}={}".format(field, expected) for field, expected in sorted(filters.items())
            )
            print("Filter ({} must match): {}".format(args.match, described))
        else:
            print("Filter: none")

        print(
            "Parsed {} user agent(s) from {}; {} after filtering".format(
                len(all_agents), args.input, len(parsed_agents)
            )
        )

        for label, key in (
            ("Browsers", "browser_family"),
            ("Operating systems", "os_family"),
            ("Device families", "device_family"),
        ):
            print("\n{}:".format(label))
            for value, count in summarize(parsed_agents, key)[:10]:
                print("  {:<30} {}".format(value, count))

        print("\nFlag counts (filtered set):")
        for field in BOOLEAN_FIELDS:
            print("  {:<20} {}".format(field, sum(1 for r in parsed_agents if r[field])))

    return parsed_agents


if __name__ == "__main__":
    # parsed_agents holds the filtered records for later review/extraction.
    parsed_agents = main()