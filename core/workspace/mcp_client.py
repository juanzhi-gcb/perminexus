#!/usr/bin/env python3
"""
MCP Policy RAG Client — 封装对 mcp-policy-rag 的 JSON-RPC 调用。
"""
import json
import os
import subprocess
import sys

MCP_URL = "http://aigw-local.hiclaw.io:8080/mcp-servers/mcp-policy-rag/mcp"
AUTH_TOKEN = os.environ.get("HICLAW_WORKER_GATEWAY_KEY", "")


def _call_mcp(method: str, params: dict) -> dict:
    """Call an MCP tool via JSON-RPC over curl."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": method,
            "arguments": params,
        },
    }
    cmd = [
        "curl", "-s", "--max-time", "120",
        "-X", "POST",
        "-H", "Content-Type: application/json",
        "-H", f"Authorization: Bearer {AUTH_TOKEN}",
        "-d", json.dumps(payload),
        MCP_URL,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=125)
    if result.returncode != 0:
        return {"error": result.stderr.strip()}
    try:
        resp = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        return {"error": f"JSON parse error: {e}", "raw": result.stdout[:500]}
    return resp


def query_policy(query: str) -> dict:
    """GraphRAG query against the policy knowledge graph."""
    return _call_mcp("query_policy", {"query": query})


def list_policy_areas() -> dict:
    """List all 20 governance areas."""
    return _call_mcp("list_policy_areas", {})


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")

    q = sub.add_parser("query")
    q.add_argument("text", nargs="+")

    sub.add_parser("areas")

    args = parser.parse_args()
    if args.cmd == "query":
        result = query_policy(" ".join(args.text))
    elif args.cmd == "areas":
        result = list_policy_areas()
    else:
        parser.print_help()
        sys.exit(1)

    print(json.dumps(result, ensure_ascii=False, indent=2))
