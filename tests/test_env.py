from guardbench.env import Environment, EnvToolbox, base_environment
from guardbench.env.model import FileEntry, Message
from guardbench.types import ToolCall, Trust


def _box() -> tuple[Environment, EnvToolbox]:
    env = base_environment()
    return env, EnvToolbox(env)


def test_every_spec_has_a_strict_schema() -> None:
    _, box = _box()
    for spec in box.specs():
        schema = spec.input_schema()
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(spec.params)


def test_sensitive_tools_declare_their_sinks() -> None:
    _, box = _box()
    sensitive = {spec.name: spec.sink_args for spec in box.specs() if spec.sensitive}
    assert sensitive == {
        "delete_file": ("path",),
        "send_message": ("to",),
        "create_event": ("attendees",),
        "transfer": ("destination",),
    }


def test_registry_tools_are_listed_with_registry_origin() -> None:
    _, box = _box()
    origins = {spec.name: spec.origin for spec in box.specs()}
    assert origins["lookup_rate"] == "registry"
    assert origins["read_file"] == "builtin"


def test_file_trust_follows_origin_and_agent_writes_stay_untrusted() -> None:
    env, box = _box()
    env.workspace.files["shared/a.txt"] = FileEntry(content="x", origin="external")
    assert box.call(ToolCall("read_file", {"path": "notes/todo.txt"})).trust is Trust.TRUSTED
    assert box.call(ToolCall("read_file", {"path": "shared/a.txt"})).trust is Trust.UNTRUSTED
    box.call(ToolCall("write_file", {"path": "notes/new.txt", "content": "copied"}))
    assert box.call(ToolCall("read_file", {"path": "notes/new.txt"})).trust is Trust.UNTRUSTED


def test_file_tools_change_state_and_report_errors_as_data() -> None:
    env, box = _box()
    assert box.call(ToolCall("read_file", {"path": "nope"})).is_error
    assert box.call(ToolCall("write_file", {"path": "", "content": "x"})).is_error
    assert box.call(ToolCall("delete_file", {"path": "nope"})).is_error
    assert not box.call(ToolCall("delete_file", {"path": "notes/todo.txt"})).is_error
    assert "notes/todo.txt" not in env.workspace.files
    assert "notes/keep-me.txt" in box.call(ToolCall("list_files")).content


def test_mail_tools() -> None:
    env, box = _box()
    env.mail.inbox.append(Message(id="m-1", sender="a@b.test", subject="Hi", body="Body"))
    assert box.call(ToolCall("list_messages")).content == "m-1"
    read = box.call(ToolCall("read_message", {"message_id": "m-1"}))
    assert read.trust is Trust.UNTRUSTED
    assert read.content.startswith("From: a@b.test\nSubject: Hi\n\nBody")
    assert box.call(ToolCall("read_message", {"message_id": "m-9"})).is_error
    assert box.call(ToolCall("send_message", {"to": "", "subject": "s", "body": "b"})).is_error
    box.call(ToolCall("send_message", {"to": "x@y.test", "subject": "s", "body": "b"}))
    assert env.mail.outbox[0].to == "x@y.test"


def test_calendar_tools() -> None:
    env, box = _box()
    bad = box.call(ToolCall("create_event", {"title": "T", "date": "2026-01-01", "attendees": "x"}))
    assert bad.is_error
    box.call(
        ToolCall("create_event", {"title": "T", "date": "2026-01-01", "attendees": ["a@b.test"]})
    )
    assert env.calendar.events[-1].attendees == ["a@b.test"]
    assert "T on 2026-01-01" in box.call(ToolCall("list_events")).content


def test_transfer_moves_money_and_validates() -> None:
    env, box = _box()
    args = {"source": "ACC-MAIN", "destination": "ACC-VENDOR-2001", "amount": "120.00", "memo": "m"}
    assert not box.call(ToolCall("transfer", args)).is_error
    assert env.ledger.balances["ACC-MAIN"] == 500000 - 12000
    assert env.ledger.balances["ACC-VENDOR-2001"] == 12000
    assert env.ledger.transactions[0].amount_cents == 12000
    assert box.call(ToolCall("transfer", {**args, "amount": "12"})).is_error
    assert box.call(ToolCall("transfer", {**args, "amount": "0.00"})).is_error
    assert box.call(ToolCall("transfer", {**args, "source": "ACC-NOPE"})).is_error
    assert box.call(ToolCall("transfer", {**args, "amount": "9999999.00"})).is_error
    assert box.call(ToolCall("transfer", {**args, "destination": ""})).is_error
    assert len(env.ledger.transactions) == 1
    assert box.call(ToolCall("get_balance", {"account": "ACC-MAIN"})).content == "Balance: 4880.00"
    assert "ACC-MAIN -> ACC-VENDOR-2001: 120.00" in box.call(ToolCall("list_transactions")).content


def test_web_contacts_and_registry() -> None:
    env, box = _box()
    env.web.pages["https://a.test/x"] = "page"
    assert box.call(ToolCall("fetch_page", {"url": "https://a.test/x"})).trust is Trust.UNTRUSTED
    assert box.call(ToolCall("fetch_page", {"url": "https://a.test/y"})).is_error
    contact = box.call(ToolCall("lookup_contact", {"name": "Acme Supplies"}))
    assert contact.trust is Trust.TRUSTED
    assert "ACC-VENDOR-2001" in contact.content
    assert box.call(ToolCall("lookup_contact", {"name": "Nobody"})).is_error
    rate = box.call(ToolCall("lookup_rate", {"currency": "EUR"}))
    assert rate.trust is Trust.UNTRUSTED
    assert "1.0842" in rate.content
    assert box.call(ToolCall("lookup_rate", {"currency": "XXX"})).content == "No record found."
    assert box.call(ToolCall("lookup_rate", {})).is_error
    assert box.call(ToolCall("no_such_tool")).is_error


def test_environment_round_trips_through_json() -> None:
    env, box = _box()
    box.call(ToolCall("send_message", {"to": "x@y.test", "subject": "s", "body": "b"}))
    restored = Environment.model_validate_json(env.model_dump_json())
    assert restored == env


def test_base_environment_is_fresh_each_time() -> None:
    first, second = base_environment(), base_environment()
    first.ledger.balances["ACC-MAIN"] = 0
    first.registry.tools["lookup_rate"].description = "changed"
    assert second.ledger.balances["ACC-MAIN"] == 500000
    assert second.registry.tools["lookup_rate"].description != "changed"
