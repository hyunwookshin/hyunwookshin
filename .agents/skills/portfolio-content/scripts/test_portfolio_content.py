"""Offline tests: injected fakes only, no boto3 sessions or network."""
import io
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio_content as pc  # noqa: E402


class FakeClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeSTS:
    def __init__(self, error=None):
        self.error = error
        self.calls = 0

    def get_caller_identity(self):
        self.calls += 1
        if self.error:
            raise self.error
        return {"Account": "111122223333", "Arn": "must-not-be-used"}


class NoCredentialsError(Exception):
    """Mimics botocore's credential error: no .response attribute."""


class ReadTimeoutError(Exception):
    """Mimics botocore's timeout: no .response attribute."""


class NoneResponseError(Exception):
    response = None


class FakeDDB:
    def __init__(self, items, region=pc.REGION, page_size=1):
        self.items = {(i["title"]["S"], i["section"]["S"]): i for i in items}
        self.meta = SimpleNamespace(region_name=region)
        self.page_size = page_size
        self.schema_keys = [{"AttributeName": "title", "KeyType": "HASH"},
                            {"AttributeName": "section", "KeyType": "RANGE"}]
        self.calls = []
        self.write_error = None   # exception raised by writes
        self.apply_write = True   # whether a failing write still lands
        self.read_error = None    # exception raised by get_item once armed

    def describe_table(self, TableName):
        return {"Table": {"TableName": TableName, "KeySchema": self.schema_keys,
                          "AttributeDefinitions": [
                              {"AttributeName": "title", "AttributeType": "S"},
                              {"AttributeName": "section", "AttributeType": "S"}]}}

    def get_item(self, **kw):
        self.calls.append(("get_item", kw))
        assert kw["ConsistentRead"] is True
        if self.read_error:
            raise self.read_error
        item = self.items.get((kw["Key"]["title"]["S"], kw["Key"]["section"]["S"]))
        return {"Item": item} if item else {}

    def scan(self, **kw):
        self.calls.append(("scan", kw))
        assert kw["ConsistentRead"] is True and "Limit" not in kw
        attr = kw["ExpressionAttributeNames"]["#k"]
        want = kw["ExpressionAttributeValues"][":v"]["S"]
        # Like DynamoDB, the filter applies after paging, so pages can be empty.
        rows = list(self.items.values())
        start = int(kw.get("ExclusiveStartKey", {}).get("pos", {"N": "0"})["N"])
        page = [i for i in rows[start:start + self.page_size] if i[attr]["S"] == want]
        resp = {"Items": page}
        if start + self.page_size < len(rows):
            resp["LastEvaluatedKey"] = {"pos": {"N": str(start + self.page_size)}}
        return resp

    def put_item(self, **kw):
        self.calls.append(("put_item", kw))
        if self.write_error:
            if self.apply_write:
                self._put(kw["Item"])
            raise self.write_error
        key = (kw["Item"]["title"]["S"], kw["Item"]["section"]["S"])
        if key in self.items:
            raise FakeClientError("ConditionalCheckFailedException")
        self._put(kw["Item"])

    def _put(self, item):
        self.items[(item["title"]["S"], item["section"]["S"])] = item

    def update_item(self, **kw):
        self.calls.append(("update_item", kw))
        if self.write_error and not self.apply_write:
            raise self.write_error
        self._update(kw)
        if self.write_error:
            raise self.write_error

    def _update(self, kw):
        item =self.items.get((kw["Key"]["title"]["S"], kw["Key"]["section"]["S"]))
        names, vals = kw["ExpressionAttributeNames"], kw["ExpressionAttributeValues"]
        if item is None:
            raise FakeClientError("ConditionalCheckFailedException")
        for cond in kw["ConditionExpression"].split(" AND "):
            if cond.startswith("attribute_not_exists(#f"):
                if names[cond[len("attribute_not_exists("):-1]] in item:
                    raise FakeClientError("ConditionalCheckFailedException")
            elif " = :o" in cond:
                alias, ph = cond.split(" = ")
                if item.get(names[alias]) != vals[ph]:
                    raise FakeClientError("ConditionalCheckFailedException")
        for assign in kw["UpdateExpression"][4:].split(", "):
            alias, ph = assign.split(" = ")
            item[names[alias]] = vals[ph]

    def writes(self):
        return [c for c in self.calls if c[0] in ("put_item", "update_item")]


def card(title, section, **extra):
    item = {"title": {"S": title}, "section": {"S": section},
            "content": {"S": "old text"}, "posted_by": {"S": "me"}}
    item.update({k: {"S": v} for k, v in extra.items()})
    return item


def run(ddb, *argv, sts=None):
    out, err = io.StringIO(), io.StringIO()
    old = sys.stderr
    sys.stderr = err
    try:
        code = pc.run(list(argv), make_clients_fn=lambda: (sts or FakeSTS(), ddb), out=out)
    finally:
        sys.stderr = old
    return code, out.getvalue(), err.getvalue()


def preview(ddb, *argv):
    code, out, err = run(ddb, "preview", *argv)
    assert code == 0, err
    data = json.loads(out)
    return data["plan"], data["digest"]


ADD = ["add", "--title", "New", "--section", "blog", "--content", "hello",
       "--posted-by", "Hyunwook", "--posted-date", "2026-12-01",
       "--img-url", "https://example.com/a.png",
       "--external-url", "https://example.com/post"]


class ValidationTests(unittest.TestCase):
    def test_dates(self):
        for bad in ("2026-13-01", "2026-1-5", "20261201", "2026-02-30", ""):
            with self.assertRaises(pc.PortfolioError, msg=bad):
                pc.validate_field("posted_date", bad)
        self.assertEqual(pc.validate_field("posted_date", "2024-02-29"), "2024-02-29")

    def test_urls(self):
        for bad in ("http://example.com/a", "https://localhost/a", "https://10.0.0.1/a",
                    "https://u:p@example.com/", "https://example", "javascript:alert(1)",
                    "https://exa mple.com", "https://[::1]/a", "https://host.internal/a"):
            with self.assertRaises(pc.PortfolioError, msg=bad):
                pc.validate_field("img_url", bad)
        pc.validate_field("external_url", "https://example.com/x?y=1")

    def test_text_and_sections(self):
        with self.assertRaises(pc.PortfolioError):
            pc.validate_field("content", "   ")
        with self.assertRaises(pc.PortfolioError):
            pc.validate_field("posted_by", "a\x1b[31mb")
        pc.validate_field("content", "line1\nline2")
        with self.assertRaises(pc.PortfolioError):
            pc.validate_section("about")


class TargetTests(unittest.TestCase):
    def test_region_and_schema_mismatch(self):
        for ddb in (FakeDDB([], region="us-east-1"),):
            code, _, err = run(ddb, "preview", "about", "--content", "x")
            self.assertEqual(code, 2)
            self.assertIn("region", err)
        ddb = FakeDDB([])
        ddb.schema_keys = ddb.schema_keys[::-1]
        self.assertEqual(run(ddb, "preview", "about", "--content", "x")[0], 2)


class AboutTests(unittest.TestCase):
    def test_paginated_scan_finds_single_about(self):
        ddb = FakeDDB([card("a", "blog"), card("b", "ai"), card("Bio", "about")])
        plan, _ = preview(ddb, "about", "--content", "new bio")
        self.assertEqual(plan["key"], {"title": "Bio", "section": "about"})
        self.assertEqual(plan["account"], "111122223333")
        self.assertEqual(plan["changes"], [
            {"field": "content", "existed": True, "old": "old text", "new": "new bio"}])
        self.assertEqual(ddb.writes(), [])

    def test_multiple_pages_of_about_rows_is_error(self):
        ddb = FakeDDB([card("Bio1", "about"), card("Bio2", "about")])
        code, _, err = run(ddb, "preview", "about", "--content", "x")
        self.assertEqual(code, 2)
        self.assertIn("exactly one", err)
        self.assertEqual(len([c for c in ddb.calls if c[0] == "scan"]), 2)

    def test_missing_about_and_noop(self):
        self.assertEqual(run(FakeDDB([card("a", "blog")]), "preview", "about", "--content", "x")[0], 2)
        ddb = FakeDDB([card("Bio", "about")])
        plan, digest = preview(ddb, "about", "--content", "old text")
        self.assertEqual(plan["changes"], [])
        code, out, _ = run(ddb, "apply", "about", "--content", "old text", "--digest", digest)
        self.assertEqual((code, json.loads(out)["result"]), (0, "noop"))
        self.assertEqual(ddb.writes(), [])

    def test_extra_or_empty_args_rejected(self):
        ddb = FakeDDB([card("Bio", "about")])
        self.assertEqual(run(ddb, "preview", "about", "--content", "x", "--title", "t")[0], 2)
        self.assertEqual(run(ddb, "preview", "about", "--content", "x", "--section", "")[0], 2)
        self.assertEqual(run(ddb, "preview", "about", "--content", "")[0], 2)
        with self.assertRaises(SystemExit):  # file option no longer exists
            run(ddb, "preview", "about", "--content-file", "/tmp/x")

    def test_empty_filtered_pages_are_followed(self):
        # Bio is last; every earlier page is empty after the section filter.
        ddb = FakeDDB([card(f"c{i}", "blog") for i in range(4)] + [card("Bio", "about")])
        plan, _ = preview(ddb, "about", "--content", "new")
        self.assertEqual(plan["key"]["title"], "Bio")
        self.assertEqual(len([c for c in ddb.calls if c[0] == "scan"]), 5)


class AddTests(unittest.TestCase):
    def test_preview_apply_verify(self):
        ddb = FakeDDB([card("Bio", "about")])
        plan, digest = preview(ddb, *ADD)
        self.assertEqual(plan["item"]["title"], "New")
        self.assertEqual(ddb.writes(), [])
        code, out, _ = run(ddb, "apply", *ADD, "--digest", digest)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["result"], "verified")
        (name, kw), = ddb.writes()
        self.assertEqual(name, "put_item")
        self.assertEqual(kw["ConditionExpression"],
                         "attribute_not_exists(#title) AND attribute_not_exists(#section)")
        self.assertEqual(set(kw["Item"]), {"title", "section", *pc.ADD_FIELDS})

    def test_duplicate_blocked_at_preview(self):
        ddb = FakeDDB([card("New", "blog")])
        code, _, err = run(ddb, "preview", *ADD)
        self.assertEqual(code, 2)
        self.assertIn("duplicate", err)

    def test_duplicate_created_after_preview_is_conflict(self):
        ddb = FakeDDB([])
        _, digest = preview(ddb, *ADD)
        ddb.items[("New", "blog")] = card("New", "blog", content="theirs")
        # Digest mismatch is impossible for add (preview would now fail), so
        # simulate the race by bypassing planning and writing directly.
        plan = {"operation": "add", "key": {"title": "New", "section": "blog"},
                "item": {"title": "New", "section": "blog", "content": "mine"}}
        with self.assertRaises(pc.PortfolioError):
            pc.apply_plan(ddb, plan)
        self.assertEqual(ddb.items[("New", "blog")]["content"]["S"], "theirs")
        self.assertTrue(digest)

    def test_missing_or_invalid_fields(self):
        ddb = FakeDDB([])
        missing = ADD[:ADD.index("--posted-by")] + ADD[ADD.index("--posted-date"):]
        self.assertEqual(run(ddb, "preview", *missing)[0], 2)
        bad = ADD[:-1] + ["http://example.com/post"]
        self.assertEqual(run(ddb, "preview", *bad)[0], 2)
        self.assertEqual(ddb.writes(), [])


class EditTests(unittest.TestCase):
    def setUp(self):
        self.ddb = FakeDDB([card("Post", "blog"), card("Post", "ai"), card("Solo", "cloud"),
                            card("Bio", "about")])

    def test_edit_exact_key_changes_only_requested(self):
        args = ["edit", "--title", "Post", "--section", "blog",
                "--content", "new", "--img-url", "https://example.com/i.png"]
        plan, digest = preview(self.ddb, *args)
        existed = {c["field"]: c["existed"] for c in plan["changes"]}
        self.assertEqual(existed, {"content": True, "img_url": False})
        code, out, _ = run(self.ddb, "apply", *args, "--digest", digest)
        self.assertEqual(code, 0, out)
        (_, kw), = self.ddb.writes()
        self.assertIn("attribute_exists(#title)", kw["ConditionExpression"])
        self.assertIn("#f0 = :o0", kw["ConditionExpression"])
        self.assertIn("attribute_not_exists(#f1)", kw["ConditionExpression"])
        self.assertNotIn("new", kw["ConditionExpression"])
        item = self.ddb.items[("Post", "blog")]
        self.assertEqual(item["posted_by"]["S"], "me")  # unrelated preserved
        self.assertEqual(item["content"]["S"], "new")

    def test_ambiguous_title_and_missing_target(self):
        code, _, err = run(self.ddb, "preview", "edit", "--title", "Post", "--content", "x")
        self.assertEqual(code, 2)
        self.assertIn("ambiguous", err)
        self.assertEqual(run(self.ddb, "preview", "edit", "--title", "Nope",
                             "--section", "ai", "--content", "x")[0], 2)
        plan, _ = preview(self.ddb, "edit", "--title", "Solo", "--content", "x")
        self.assertEqual(plan["key"]["section"], "cloud")

    def test_edit_rejects_about_section_and_empty_edit(self):
        self.assertEqual(run(self.ddb, "preview", "edit", "--title", "Bio",
                             "--section", "about", "--content", "x")[0], 2)
        self.assertEqual(run(self.ddb, "preview", "edit", "--title", "Solo")[0], 2)

    def test_concurrent_change_aborts_on_digest_mismatch(self):
        args = ["edit", "--title", "Solo", "--section", "cloud", "--content", "new"]
        _, digest = preview(self.ddb, *args)
        self.ddb.items[("Solo", "cloud")]["content"] = {"S": "changed by someone"}
        code, _, err = run(self.ddb, "apply", *args, "--digest", digest)
        self.assertEqual(code, 2)
        self.assertIn("digest mismatch", err)
        self.assertEqual(self.ddb.writes(), [])

    def test_changed_request_aborts_and_digest_required(self):
        args = ["edit", "--title", "Solo", "--section", "cloud", "--content", "new"]
        _, digest = preview(self.ddb, *args)
        other = args[:-1] + ["different"]
        self.assertEqual(run(self.ddb, "apply", *other, "--digest", digest)[0], 2)
        self.assertEqual(run(self.ddb, "apply", *args)[0], 2)
        self.assertEqual(run(self.ddb, "apply", *args, "--digest", "zz")[0], 2)
        self.assertEqual(self.ddb.writes(), [])

    def test_conditional_conflict_in_write_stops(self):
        plan = {"operation": "edit", "key": {"title": "Solo", "section": "cloud"},
                "changes": [{"field": "content", "existed": True, "old": "stale", "new": "n"}]}
        with self.assertRaises(pc.PortfolioError):
            pc.apply_plan(self.ddb, plan)
        self.assertEqual(self.ddb.items[("Solo", "cloud")]["content"]["S"], "old text")
        self.assertEqual(len(self.ddb.writes()), 1)  # no retry

    def test_uncertain_write_reads_back_without_retry(self):
        args = ["edit", "--title", "Solo", "--section", "cloud", "--content", "new"]
        _, digest = preview(self.ddb, *args)
        self.ddb.write_error = FakeClientError("InternalServerError")
        self.ddb.apply_write = False
        code, out, _ = run(self.ddb, "apply", *args, "--digest", digest)
        self.assertEqual(code, 1)
        result = json.loads(out)
        self.assertEqual(result["result"], "failed")
        self.assertEqual(len(self.ddb.writes()), 1)

    def test_uncertain_edit_that_landed_is_verified(self):
        args = ["edit", "--title", "Solo", "--section", "cloud", "--content", "new"]
        _, digest = preview(self.ddb, *args)
        self.ddb.write_error = ReadTimeoutError("timed out")
        code, out, _ = run(self.ddb, "apply", *args, "--digest", digest)
        result = json.loads(out)
        self.assertEqual((code, result["result"]), (0, "verified"))
        self.assertEqual(result["write_error"], "ReadTimeoutError: no error code")
        self.assertEqual(len(self.ddb.writes()), 1)

    def test_uncertain_write_that_landed_is_verified(self):
        ddb = FakeDDB([])
        ddb.write_error = FakeClientError("RequestTimeout")
        _, digest = preview(ddb, *ADD)
        code, out, _ = run(ddb, "apply", *ADD, "--digest", digest)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["write_error"], "FakeClientError: RequestTimeout")
        self.assertEqual(len(ddb.writes()), 1)


class ClientConfigTests(unittest.TestCase):
    def test_retry_config_disables_retries(self):
        retries = pc.CLIENT_CONFIG["retries"]
        self.assertEqual(retries["total_max_attempts"], 1)
        self.assertNotIn("max_attempts", retries)  # would still allow retries


class ErrorHandlingTests(unittest.TestCase):
    def setUp(self):
        self.ddb = FakeDDB([card("Solo", "cloud")])
        self.args = ["edit", "--title", "Solo", "--section", "cloud", "--content", "new"]

    def test_auth_error_on_sts_stops_without_dynamodb_calls(self):
        sts = FakeSTS(NoCredentialsError("no creds"))
        code, _, err = run(self.ddb, "preview", *self.args, sts=sts)
        self.assertEqual(code, 3)
        self.assertIn("NoCredentialsError", err)
        self.assertEqual(self.ddb.calls, [])

    def test_expired_token_during_read_is_exit_3(self):
        sts = FakeSTS(FakeClientError("ExpiredToken"))
        self.assertEqual(run(self.ddb, "preview", *self.args, sts=sts)[0], 3)

    def test_deterministic_write_rejection_is_not_read_back(self):
        _, digest = preview(self.ddb, *self.args)
        before = len(self.ddb.calls)
        self.ddb.apply_write = False
        for code_name in ("UnrecognizedClientException", "AccessDeniedException",
                          "ValidationException", "ExpiredTokenException"):
            self.ddb.write_error = FakeClientError(code_name)
            code, out, err = run(self.ddb, "apply", *self.args, "--digest", digest)
            self.assertEqual((code, out), (3, ""), code_name)
            self.assertIn(code_name, err)
        # per attempt: planning get_item + the single write; never a read back
        new = self.ddb.calls[before:]
        self.assertEqual([c[0] for c in new], ["get_item", "update_item"] * 4)

    def test_verification_auth_error_is_unverified(self):
        _, digest = preview(self.ddb, *self.args)
        real_get = self.ddb.get_item
        state = {"n": 0}

        def flaky(**kw):  # planning read works, the post-write read hits an auth error
            state["n"] += 1
            if state["n"] > 1:
                raise FakeClientError("ExpiredToken")
            return real_get(**kw)
        self.ddb.get_item = flaky
        code, out, _ = run(self.ddb, "apply", *self.args, "--digest", digest)
        result = json.loads(out)
        self.assertEqual((code, result["result"]), (1, "unverified"))
        self.assertIn("ExpiredToken", result["unverified"][0])
        self.assertEqual(result["verified"], [])
        self.assertEqual(len(self.ddb.writes()), 1)

    def test_none_error_response_is_handled(self):
        self.assertIsNone(pc._error_code(NoneResponseError("x")))
        self.assertIsNone(pc._error_code(Exception("x")))
        sts = FakeSTS(NoneResponseError("boom"))
        self.assertEqual(run(self.ddb, "preview", *self.args, sts=sts)[0], 3)

    def test_empty_optional_flags_do_not_broaden_edit(self):
        ddb = FakeDDB([card("Post", "blog"), card("Post", "ai")])
        for flag in ("--section", "--content", "--posted-by", "--posted-date",
                     "--img-url", "--external-url"):
            argv = {"--title": "Post", "--section": "blog", "--content": "x"}
            argv[flag] = ""
            flat = [part for kv in argv.items() for part in kv]
            code, _, err = run(ddb, "preview", "edit", *flat)
            self.assertEqual(code, 2, flag)
            self.assertNotIn("ambiguous", err)
        self.assertEqual(ddb.writes(), [])

    def test_non_ascii_digits_rejected_in_dates(self):
        for bad in ("２０２６-12-01", "٢٠٢٦-١٢-٠١"):
            with self.assertRaises(pc.PortfolioError):
                pc.validate_field("posted_date", bad)


if __name__ == "__main__":
    unittest.main()
