"""Sentry 3.1 streamed spans. The only transport is an in-memory sink."""
import json
from math import isfinite
import re
import sys

import sentry_sdk as sdk
from sentry_sdk.transport import Transport

from local_model import MODEL

AGENT = "MinuteMargin"
TOOLS = {"list_transfers", "inspect_lift", "join_outages", "verify_transfer", "find_transfer"}
ACTIONS = {"invoke_agent": {AGENT}, "execute_tool": TOOLS, "chat": {MODEL}}
NAMES = {f"{op} {n}" for op, choices in ACTIONS.items() for n in choices}
ENUM = {
    "sentry.op": {"gen_ai." + op for op in ACTIONS},
    "gen_ai.operation.name": set(ACTIONS),
    "gen_ai.agent.name": {AGENT},
    "gen_ai.request.model": {MODEL},
    "gen_ai.response.model": {MODEL},
    "gen_ai.provider.name": {"llama.cpp"},
    "gen_ai.tool.name": TOOLS,
    "margin.strategy": {"probe", "join", "policy"},
    "margin.outcome": {"found", "none", "open", "miss", "wait"},
}
COUNTS = {"gen_ai.usage." + key + "_tokens" for key in ("input", "output", "total")}
COUNTS |= {"margin.candidates", "margin.checked", "margin.round", "margin.wait_min"}
TIMES = {"margin.prefill_ms", "margin.decode_ms"}
DATA = dict(user_info=False, cookies={"mode": "off"}, http_headers={"request": {"mode": "off"}},
            http_bodies=[], url_query_params={"mode": "off"}, graphql=dict(document=False, variables=False),
            gen_ai=dict(inputs=False, outputs=False), mcp=dict(inputs=False, outputs=False),
            database_query_data=False, queues=False, stack_frame_variables=False, frame_context_lines=0)


def allowed(k, v):
    if k in ENUM:
        return type(v) is str and v in ENUM[k]
    if k in COUNTS:
        return type(v) is int and 0 <= v <= 2048
    return k in TIMES and type(v) in (float, int) and isfinite(v) and 0 <= v < 90000


def scrub(event, hint):
    return {"name": event["name"] if event.get("name") in NAMES else "redacted",
            "attributes": {k: v for k, v in event.get("attributes", {}).items() if allowed(k, v)}}


def require(condition):
    if not condition:
        raise ValueError("Unexpected Sentry envelope or unsafe field")


def read_wire(wire):
    """Validate headers AND the actual serialized body. No raw fallback on failure."""
    head, header, payload = wire.split(b"\n", 2)
    root, item, body = map(json.loads, (head, header, payload))
    require(set(root) == {"sent_at", "trace"})
    require(re.fullmatch(r"[\d.:T-]+Z", root["sent_at"]))
    trace = root["trace"]
    require(set(trace) == {"trace_id", "sample_rand", "transaction", "sample_rate", "sampled"})
    require(re.fullmatch("[0-9a-f]{32}", trace["trace_id"]))
    require(re.fullmatch(r"0\.\d+|1\.0+", trace["sample_rand"]))
    require(trace["transaction"] == f"invoke_agent {AGENT}" and trace["sampled"] == "true"
            and trace["sample_rate"] == "1.0")
    require(set(item) == {"item_count", "type", "content_type", "length"})
    require(item["type"] == "span" and item["content_type"] == "application/vnd.sentry.items.span.v2+json")
    require(item["length"] == len(payload.removesuffix(b"\n")))
    require(set(body) == {"version", "items"} and body["version"] == 2)
    require(len(body["items"]) == item["item_count"] > 0)
    for span in body["items"]:
        fields = {"trace_id", "span_id", "name", "status", "is_segment",
                  "start_timestamp", "end_timestamp", "attributes"}
        require(type(span["is_segment"]) is bool)
        if not span["is_segment"]:
            fields.add("parent_span_id")
            require(re.fullmatch("[0-9a-f]{16}", span["parent_span_id"]))
        require(set(span) == fields and span["trace_id"] == trace["trace_id"])
        require(re.fullmatch("[0-9a-f]{16}", span["span_id"]))
        require(span["name"] in NAMES and span["status"] == "ok")
        for key in ("start_timestamp", "end_timestamp"):
            require(type(span[key]) in (int, float) and isfinite(span[key]))
        require(span["start_timestamp"] <= span["end_timestamp"])
        for key, typed in span["attributes"].items():
            require(set(typed) == {"value", "type"} and allowed(key, typed["value"]))
            require(typed["type"] in ("integer", "double", "string"))
    return body["items"]


class Inbox(Transport):
    def __init__(self):
        super().__init__()
        self.wires = []
        self.rejected = 0

    def capture_envelope(self, envelope):
        try:
            wire = envelope.serialize()
            read_wire(wire)
        except Exception:
            self.rejected += 1
        else:
            self.wires.append(wire)

    def drain(self):
        sdk.flush(timeout=5)
        require(self.rejected == 0 and self.wires)
        wires, self.wires = self.wires, []
        return wires


def offline():
    # CLI-only process. Deny socket creation and DNS in the Python parent.
    def deny(event, args):
        if event.startswith("socket."):
            raise PermissionError("Offline mode")
    sys.addaudithook(deny)
    inbox = Inbox()
    sdk.init(dsn="https://local@offline.invalid/1", transport=inbox,
             traces_sample_rate=1.0, default_integrations=False, auto_enabling_integrations=False,
             debug=False, release="", server_name="", project_root="", environment="",
             data_collection=DATA, max_breadcrumbs=0, max_request_body_size="never",
             sample_rate=0.0, before_send=lambda *_: None, before_send_span=scrub,
             before_send_log=lambda *_: None, before_send_metric=lambda *_: None,
             before_send_check_in=lambda *_: None, trace_propagation_targets=[],
             send_client_reports=False, auto_session_tracking=False, spotlight=False,
             enable_backpressure_handling=False, enable_db_query_source=False,
             enable_http_request_source=False, profile_session_sample_rate=0.0)
    require(sdk.get_client().transport is inbox)
    return inbox


def span(op, name, **extra):
    require(name in ACTIONS[op])
    attrs = {"sentry.op": "gen_ai." + op, "gen_ai.operation.name": op,
             "gen_ai.agent.name": AGENT, **{"margin." + k: v for k, v in extra.items()}}
    if op == "chat":
        attrs.update({"gen_ai.provider.name": "llama.cpp", "gen_ai.request.model": MODEL})
    if op == "execute_tool":
        attrs["gen_ai.tool.name"] = name
    return sdk.start_span(name=f"{op} {name}", attributes=attrs)
