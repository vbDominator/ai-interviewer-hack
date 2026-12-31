"""JSON-lines entrypoint for the harness (the harness --cmd mode and any other
host that speaks JSON lines). Stdout carries replies only."""
import json
import sys
import traceback

from interviewer import Copilot

METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


def main():
    copilot = Copilot()
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            request = json.loads(raw.decode("utf-8"))
            if request["method"] not in METHODS:
                raise ValueError("unknown method %r" % (request["method"],))
            result = getattr(copilot, request["method"])(**request["params"])
            reply = {"result": {} if result is None else result}
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            reply = {"error": {"message": "%s: %s" % (type(exc).__name__, exc)}}
        sys.stdout.buffer.write(json.dumps(reply).encode("ascii") + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()