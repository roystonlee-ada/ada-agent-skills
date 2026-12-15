import argparse
import collections
import json
import re
import subprocess
import sys

GENERIC_AGENT_NAMES = {"support agent", "agent", "live agent", "human agent", "customer support", "support"}
PAGE_LIMIT = 100
MAX_SIGNOFF_WORDS = 4
SUCCEEDED = "succeeded"
CLOSERS = ("terima kasih", "thank you", "thanks", "best regards", "kind regards", "regards", "salam", "sincerely")


def cluster_of(row: dict) -> str:
    return row.get("generated_topic") or row.get("primary_intent_name") or "(unsorted)"


def succeeded_handoffs(details: dict) -> list[dict]:
    return [h for h in details.get("handoffs", []) if h.get("status") == SUCCEEDED]


def size_clusters(rows: list[dict], details_by_id: dict[str, dict]) -> dict:
    sized = collections.Counter()
    failed_only = collections.Counter()
    unchecked = collections.Counter()
    for row in rows:
        cluster = cluster_of(row)
        details = details_by_id.get(row["id"])
        if details is None:
            unchecked[cluster] += 1
        elif succeeded_handoffs(details):
            sized[cluster] += 1
        else:
            failed_only[cluster] += 1
    return {"sized": dict(sized), "failed_only": dict(failed_only), "unchecked": dict(unchecked)}


def targets_by_id(details_list: list[dict]) -> dict[str, dict]:
    grouped: dict[str, dict] = {}
    for details in details_list:
        for h in succeeded_handoffs(details):
            entry = grouped.setdefault(h["target_id"], {"names": set(), "count": 0})
            entry["names"].add(h.get("target_name", ""))
            entry["count"] += 1
    return {k: {"names": sorted(v["names"]), "count": v["count"]} for k, v in grouped.items()}


def signoff(text: str) -> str | None:
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    last = re.sub(r"^[-~\u2014\u2013,\s]+|[,.!\s]+$", "", lines[-1])
    lowered = last.lower()
    for closer in CLOSERS:
        if lowered == closer:
            return None
        if lowered.startswith(closer) and lowered[len(closer)] in ", ":
            last = last[len(closer):].lstrip(", ")
    words = last.split()
    if not words or len(words) > MAX_SIGNOFF_WORDS or re.search(r"[?:\d]", last):
        return None
    return last.lower()


def human_messages(transcript: list[dict]) -> list[dict]:
    return [m for m in transcript if m.get("source") == "agent" and m.get("text")]


def tell_agents_apart(transcripts: list[list[dict]]) -> dict[str, dict]:
    people: dict[str, dict] = {}
    for transcript in transcripts:
        for m in human_messages(transcript):
            info = m.get("agent_info") or {}
            name = (info.get("name") or "").strip()
            if name and name.lower() not in GENERIC_AGENT_NAMES:
                person = name.lower()
            else:
                person = signoff(m["text"]) or f"unsigned (id {info.get('id', '?')})"
            entry = people.setdefault(person, {"ids": set(), "replies": 0})
            entry["ids"].add(info.get("id", "?"))
            entry["replies"] += 1
    return {k: {"ids": sorted(v["ids"]), "replies": v["replies"]} for k, v in people.items()}


def collect_pages(fetch_page, limit: int = PAGE_LIMIT) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        batch = fetch_page(page, limit)
        items.extend(batch)
        if len(batch) < limit:
            return items
        page += 1


def adacli_knowledge_page(instance: str):
    def fetch(page: int, limit: int) -> list[dict]:
        out = subprocess.run(
            ["adacli", instance, "knowledge", "list", "--json", "--limit", str(limit), "--page", str(page)],
            capture_output=True, text=True, check=True,
        ).stdout
        data = json.loads(out)
        return data["items"] if isinstance(data, dict) else data
    return fetch


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("size")
    s.add_argument("search_json")
    s.add_argument("details_json", help="JSON object of conversation id to its details")
    a = sub.add_parser("agents")
    a.add_argument("transcripts_json", help="JSON list of transcripts, each a list of messages")
    k = sub.add_parser("knowledge-count")
    k.add_argument("instance")
    args = p.parse_args()
    if args.cmd == "size":
        rows = json.load(open(args.search_json))
        rows = rows["items"] if isinstance(rows, dict) else rows
        details = json.load(open(args.details_json))
        result = size_clusters(rows, details)
        result["targets"] = targets_by_id(list(details.values()))
    elif args.cmd == "agents":
        result = tell_agents_apart(json.load(open(args.transcripts_json)))
    else:
        result = {"articles": len(collect_pages(adacli_knowledge_page(args.instance)))}
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
