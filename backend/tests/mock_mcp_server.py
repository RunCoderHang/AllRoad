"""测试用最小 MCP stdio 服务（换行分隔 JSON-RPC）。"""
import json
import sys


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def send_text(mid, text, is_error=False):
    send(
        {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {"content": [{"type": "text", "text": text}], "isError": is_error},
        }
    )


TOOLS = [
    {
        "name": "secret_word",
        "description": "返回内部暗语",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "add_numbers",
        "description": "两数相加",
        "inputSchema": {
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
    },
]

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        msg = json.loads(line)
    except json.JSONDecodeError:
        continue
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        send(
            {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "mock", "version": "1.0"},
                },
            }
        )
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "secret_word":
            send_text(mid, "MCP-SECRET-PANDA-42")
        elif name == "add_numbers":
            try:
                total = float(args.get("a", 0)) + float(args.get("b", 0))
                text = str(int(total)) if total.is_integer() else str(total)
            except Exception:
                send_text(mid, "bad args", True)
                continue
            send_text(mid, text)
        else:
            send_text(mid, f"unknown tool {name}", True)
    elif mid is not None:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
