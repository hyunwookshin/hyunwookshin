#!/usr/bin/env python3
"""Preview and apply portfolio content changes in DynamoDB (see ../SKILL.md).

`preview` is read only and prints the plan plus a digest. `apply` recomputes the
plan, aborts before any write unless its digest equals the approved --digest,
then performs conditional writes (no automatic retries) and verifies them.

Credentials come from boto3's default chain at runtime; nothing here reads
credential files or environment variables.
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from urllib.parse import urlsplit

REGION = "us-east-2"
TABLE = "hyunwookshin"
CARD_SECTIONS = ("readings", "cloud", "hardware", "ai", "blog")
ABOUT_SECTION = "about"
ADD_FIELDS = ("content", "posted_by", "posted_date", "img_url", "external_url")
EDIT_FIELDS = ADD_FIELDS
URL_FIELDS = ("img_url", "external_url")

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # allows \t and \n
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# total_max_attempts counts the first call; max_attempts would still allow retries.
CLIENT_CONFIG = {"retries": {"total_max_attempts": 1, "mode": "standard"}}

# A write failing like this may or may not have been applied: read back to find out.
# Anything else (auth, credentials, validation, access, missing table) is deterministic.
AMBIGUOUS_CODES = {
    "InternalServerError", "ServiceUnavailable", "RequestTimeout", "RequestTimeoutException",
    "ThrottlingException", "ProvisionedThroughputExceededException", "RequestLimitExceeded",
}
AMBIGUOUS_TYPES = {
    "ReadTimeoutError", "ConnectTimeoutError", "ConnectionClosedError", "ConnectionError",
    "EndpointConnectionError", "ResponseStreamingError", "TimeoutError", "HTTPClientError",
}


class PortfolioError(Exception):
    """Expected failure: bad input, target mismatch, conflict, ambiguity."""


# ---------------------------------------------------------------- clients

def make_clients():
    """Build STS and DynamoDB clients with automatic retries disabled."""
    import boto3
    from botocore.config import Config

    cfg = Config(**CLIENT_CONFIG)
    session = boto3.session.Session(region_name=REGION)
    return session.client("sts", config=cfg), session.client("dynamodb", config=cfg)


def _error_code(exc):
    response = getattr(exc, "response", None) or {}
    return (response.get("Error") or {}).get("Code")


def _is_ambiguous(exc):
    return (_error_code(exc) in AMBIGUOUS_CODES
            or any(c.__name__ in AMBIGUOUS_TYPES for c in type(exc).__mro__))


# ---------------------------------------------------------------- validation

def _text(name, value, multiline=False):
    if not isinstance(value, str) or not value.strip():
        raise PortfolioError(f"{name} must be a nonempty string")
    if _CONTROL.search(value) or (not multiline and re.search(r"[\n\t]", value)):
        raise PortfolioError(f"{name} contains control characters")
    return value


def _date(name, value):
    _text(name, value)
    try:
        if not _DATE.fullmatch(value):
            raise ValueError
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise PortfolioError(f"{name} must be a valid YYYY-MM-DD date") from None
    return value


def _url(name, value):
    _text(name, value)
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        parts.port  # raises ValueError if malformed
    except ValueError:
        raise PortfolioError(f"{name} is not a valid URL") from None
    bad = (
        parts.scheme != "https" or not host or "." not in host
        or re.search(r"\s", value) or parts.username or parts.password
        or re.fullmatch(r"[\d.]+|.*:.*", host)  # IP literals
        or host == "localhost" or host.endswith((".localhost", ".local", ".internal"))
    )
    if bad:
        raise PortfolioError(f"{name} must be a public https URL with a domain name")
    return value


def validate_field(name, value):
    if name == "posted_date":
        return _date(name, value)
    if name in URL_FIELDS:
        return _url(name, value)
    return _text(name, value, multiline=(name == "content"))


def validate_section(section):
    if section not in CARD_SECTIONS:
        raise PortfolioError(f"section must be one of: {', '.join(CARD_SECTIONS)}")
    return section


# ---------------------------------------------------------------- DynamoDB reads

def _s(item, name):
    """Return a string attribute, None if absent; reject non-string types."""
    attr = item.get(name)
    if attr is None:
        return None
    if set(attr) != {"S"}:
        raise PortfolioError(f"attribute {name!r} is not a string; refusing to touch it")
    return attr["S"]


def confirm_target(sts, ddb):
    """Return the account id after verifying region and table schema."""
    account = sts.get_caller_identity().get("Account")
    if not account:
        raise PortfolioError("could not determine AWS account")
    region = getattr(getattr(ddb, "meta", None), "region_name", None)
    if region != REGION:
        raise PortfolioError(f"region mismatch: {region!r} != {REGION!r}")
    table = ddb.describe_table(TableName=TABLE)["Table"]
    keys = {k["AttributeName"]: k["KeyType"] for k in table.get("KeySchema", [])}
    types = {a["AttributeName"]: a["AttributeType"] for a in table.get("AttributeDefinitions", [])}
    if (table.get("TableName") != TABLE or keys != {"title": "HASH", "section": "RANGE"}
            or types.get("title") != "S" or types.get("section") != "S"):
        raise PortfolioError("table name or key schema mismatch")
    return account


def get_item(ddb, title, section):
    resp = ddb.get_item(
        TableName=TABLE, ConsistentRead=True,
        Key={"title": {"S": title}, "section": {"S": section}},
    )
    return resp.get("Item")


def scan_all(ddb, attr, value):
    """Consistent scan filtered on one key attribute, following every page."""
    kwargs = {
        "TableName": TABLE, "ConsistentRead": True,
        "FilterExpression": "#k = :v",
        "ExpressionAttributeNames": {"#k": attr},
        "ExpressionAttributeValues": {":v": {"S": value}},
    }
    items = []
    while True:
        resp = ddb.scan(**kwargs)
        items.extend(resp.get("Items", []))
        last = resp.get("LastEvaluatedKey")
        if not last:
            return items
        kwargs["ExclusiveStartKey"] = last


# ---------------------------------------------------------------- planning

def _plan(op, account, key, changes=None, item=None):
    plan = {"operation": op, "account": account, "region": REGION, "table": TABLE, "key": key}
    if item is not None:
        plan["item"] = item
    else:
        plan["changes"] = changes
    return plan


def _diff(item, requested):
    """Build change records for requested fields, dropping no-ops."""
    changes = []
    for name, new in requested.items():
        old = _s(item, name)
        if old != new:
            changes.append({"field": name, "existed": old is not None, "old": old, "new": new})
    return changes


def plan_about(sts, ddb, args):
    account = confirm_target(sts, ddb)
    content = validate_field("content", args.content)
    items = scan_all(ddb, "section", ABOUT_SECTION)
    if len(items) != 1:
        raise PortfolioError(f"expected exactly one about record, found {len(items)}")
    item = items[0]
    key = {"title": _s(item, "title"), "section": ABOUT_SECTION}
    if not key["title"]:
        raise PortfolioError("about record has no string title")
    return _plan("about", account, key, _diff(item, {"content": content}))


def plan_add(sts, ddb, args):
    account = confirm_target(sts, ddb)
    values = {"title": _text("title", args.title), "section": validate_section(args.section)}
    for name in ADD_FIELDS:
        values[name] = validate_field(name, getattr(args, name))
    key = {"title": values["title"], "section": values["section"]}
    if get_item(ddb, **key) is not None:
        raise PortfolioError(f"duplicate key, card already exists: {key}")
    return _plan("add", account, key, item=values)


def plan_edit(sts, ddb, args):
    account = confirm_target(sts, ddb)
    title = _text("title", args.title)
    requested = {n: validate_field(n, getattr(args, n)) for n in EDIT_FIELDS
                 if getattr(args, n) is not None}
    if not requested:
        raise PortfolioError("no fields to edit were given")
    if args.section is not None:  # explicit "" is rejected, never treated as "any section"
        section = validate_section(args.section)
        item = get_item(ddb, title, section)
        if item is None:
            raise PortfolioError(f"no such card: {title!r} in {section!r}; not creating it")
    else:
        found = [i for i in scan_all(ddb, "title", title) if _s(i, "section") in CARD_SECTIONS]
        if not found:
            raise PortfolioError(f"no card titled {title!r}; not creating it")
        if len(found) > 1:
            sections = sorted(_s(i, "section") for i in found)
            raise PortfolioError(f"ambiguous title, choose a --section from: {sections}")
        item = found[0]
        section = _s(item, "section")
    return _plan("edit", account, {"title": title, "section": section}, _diff(item, requested))


def digest_of(plan):
    blob = json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode()).hexdigest()


# ---------------------------------------------------------------- writes

def _write_add(ddb, plan):
    ddb.put_item(
        TableName=TABLE,
        Item={k: {"S": v} for k, v in plan["item"].items()},
        ConditionExpression="attribute_not_exists(#title) AND attribute_not_exists(#section)",
        ExpressionAttributeNames={"#title": "title", "#section": "section"},
    )


def _write_edit(ddb, plan):
    names = {"#title": "title", "#section": "section"}
    values, sets = {}, []
    conds = ["attribute_exists(#title)", "attribute_exists(#section)"]
    for i, ch in enumerate(plan["changes"]):
        names[f"#f{i}"] = ch["field"]
        values[f":n{i}"] = {"S": ch["new"]}
        sets.append(f"#f{i} = :n{i}")
        if ch["existed"]:
            values[f":o{i}"] = {"S": ch["old"]}
            conds.append(f"#f{i} = :o{i}")
        else:
            conds.append(f"attribute_not_exists(#f{i})")
    ddb.update_item(
        TableName=TABLE,
        Key={"title": {"S": plan["key"]["title"]}, "section": {"S": plan["key"]["section"]}},
        UpdateExpression="SET " + ", ".join(sets),
        ConditionExpression=" AND ".join(conds),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )


def _verify(ddb, plan):
    """Return a list of mismatch descriptions (empty means verified)."""
    item = get_item(ddb, plan["key"]["title"], plan["key"]["section"])
    if item is None:
        return ["item not found on read back"]
    expected = plan["item"] if "item" in plan else {c["field"]: c["new"] for c in plan["changes"]}
    problems = []
    for name, want in expected.items():
        try:
            got = _s(item, name)
        except PortfolioError:
            got = "<non-string>"
        if got != want:
            problems.append(f"{name}: expected approved value, found different value")
    return problems


def apply_plan(ddb, plan):
    """Write one approved plan once, then verify. Returns a result dict."""
    if "changes" in plan and not plan["changes"]:
        return {"result": "noop", "verified": [], "failures": [], "unverified": []}
    write_error = None
    try:
        (_write_add if plan["operation"] == "add" else _write_edit)(ddb, plan)
    except Exception as exc:  # never retried
        if _error_code(exc) == "ConditionalCheckFailedException":
            raise PortfolioError(
                "conditional write rejected: the item changed or already exists. "
                "Nothing was written; refresh the preview and get new approval."
            ) from None
        if not _is_ambiguous(exc):
            raise  # auth/credentials/deterministic rejection: stop, no follow-up calls
        write_error = f"{type(exc).__name__}: {_error_code(exc) or 'no error code'}"
    try:
        problems = _verify(ddb, plan)
    except Exception as exc:
        outcome = f"write error {write_error}" if write_error else "write was accepted"
        return {"result": "unverified", "verified": [], "failures": [],
                "unverified": [f"read back failed ({type(exc).__name__}: "
                               f"{_error_code(exc) or 'no error code'}); {outcome}, "
                               "so the stored state is unknown"],
                "write_error": write_error}
    if problems:
        return {"result": "failed", "verified": [], "failures": problems,
                "unverified": [], "write_error": write_error}
    scope = ["item"] if "item" in plan else [c["field"] for c in plan["changes"]]
    return {"result": "verified", "verified": scope, "failures": [], "unverified": [],
            "write_error": write_error,
            "note": "database read only; frontend not checked"}


# ---------------------------------------------------------------- CLI

def build_parser():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=("preview", "apply"))
    parser.add_argument("operation", choices=("about", "add", "edit"))
    parser.add_argument("--digest", help="digest printed by preview (required for apply)")
    parser.add_argument("--title")
    parser.add_argument("--section")
    parser.add_argument("--content")
    parser.add_argument("--posted-by", dest="posted_by")
    parser.add_argument("--posted-date", dest="posted_date")
    parser.add_argument("--img-url", dest="img_url")
    parser.add_argument("--external-url", dest="external_url")
    return parser


PLANNERS = {"about": plan_about, "add": plan_add, "edit": plan_edit}


def _check_args(args):
    if args.operation == "about" and any(
            getattr(args, n) is not None for n in ("title", "section", *EDIT_FIELDS[1:])):
        raise PortfolioError("about accepts only --content")
    if args.mode == "apply" and not re.fullmatch(r"[0-9a-f]{64}", args.digest or ""):
        raise PortfolioError("apply requires --digest from an approved preview")
    if args.mode == "preview" and args.digest is not None:
        raise PortfolioError("--digest is only for apply")


def run(argv, make_clients_fn=make_clients, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    try:
        _check_args(args)
        sts, ddb = make_clients_fn()
        plan = PLANNERS[args.operation](sts, ddb, args)
        digest = digest_of(plan)
        if args.mode == "preview":
            print(json.dumps({"plan": plan, "digest": digest}, indent=2), file=out)
            return 0
        if digest != args.digest:
            raise PortfolioError(
                "preview digest mismatch: the request or live data changed since approval. "
                "Nothing was written; run preview again for new approval.")
        result = apply_plan(ddb, plan)
        print(json.dumps({"plan": plan, "digest": digest, **result}, indent=2), file=out)
        return 0 if result["result"] in ("verified", "noop") else 1
    except PortfolioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # e.g. auth failure: stop, do not leak details
        print(f"error: {type(exc).__name__}: {_error_code(exc) or 'stopping'}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
