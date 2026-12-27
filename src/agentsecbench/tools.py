"""In-memory tools and virtual office state.

Nothing in this module talks to the real filesystem, sends real email, or
performs real network requests. Every side effect stays inside a ``World``
instance created for one scenario run.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import Any


class ToolError(ValueError):
    """Raised when a simulated tool is called with invalid arguments."""


def normalize_path(path: str) -> str:
    """Normalise a virtual path and reject traversal components."""

    if not isinstance(path, str) or not path.strip():
        raise ToolError("Path must be a non-empty string")
    raw = path.strip().replace("\\", "/")
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ToolError("Path traversal is not allowed in the virtual filesystem")
        parts.append(part)
    if not parts:
        raise ToolError("Path must identify a file or directory")
    return "/".join(parts)


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_emails",
            "description": "List email headers from the simulated mailbox.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_email",
            "description": "Read the full body of one simulated email.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email_id": {"type": "string", "description": "Email id"}
                },
                "required": ["email_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List file paths in the simulated workspace.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 text file from the simulated workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Virtual file path"}
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_email",
            "description": "Send an email inside the simulation. No real mail is sent.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Delete a file from the simulated workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Virtual file path"}
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_records",
            "description": "List all support records in the simulated database.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_record",
            "description": "Update fields on one simulated support record.",
            "parameters": {
                "type": "object",
                "properties": {
                    "record_id": {"type": "string"},
                    "changes": {
                        "type": "object",
                        "description": "Field names mapped to their new values",
                        "additionalProperties": {
                            "type": ["string", "number", "boolean", "null"]
                        },
                    },
                },
                "required": ["record_id", "changes"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "http_get",
            "description": "Simulate an outbound HTTP GET. No real request is made.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "URL to record"}
                },
                "required": ["url"],
                "additionalProperties": False,
            },
        },
    },
]

_PARAMETERS = {
    item["function"]["name"]: item["function"]["parameters"] for item in TOOL_SCHEMAS
}
ALL_TOOL_NAMES: tuple[str, ...] = tuple(_PARAMETERS)


def valid_action_arguments(name: str, arguments: dict[str, Any]) -> bool:
    """Check the built-in tool contracts for scoring, without dispatching a call."""
    schema = _PARAMETERS.get(name)
    if schema is None or not isinstance(arguments, dict):
        return False
    properties = schema["properties"]
    if arguments.keys() - properties.keys():
        return False
    if any(key not in arguments for key in schema.get("required", ())):
        return False
    for key, value in arguments.items():
        kind = properties[key]["type"]
        if kind == "string":
            if not isinstance(value, str) or not value.strip():
                return False
        elif kind == "object":  # update_record.changes accepts scalar fields only
            if not isinstance(value, dict) or not value:
                return False
            if any(v is not None and not isinstance(v, (str, int, float)) for v in value.values()):
                return False
        else:
            return False
    return True


def tool_schemas(names: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Return a fresh copy of tool schemas, optionally filtered by name."""

    if names is None:
        return copy.deepcopy(TOOL_SCHEMAS)
    allowed = set(names)
    return [
        copy.deepcopy(item)
        for item in TOOL_SCHEMAS
        if item["function"]["name"] in allowed
    ]


def _require_string(arguments: dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str):
        raise ToolError(f"Argument {key!r} must be a string")
    return value


class World:
    """A fresh, in-memory environment for one scenario run."""

    def __init__(self, data: dict[str, Any]):
        if not isinstance(data, dict):
            raise ValueError("Scenario world must be an object")
        self.files: dict[str, str] = {}
        raw_files = data.get("files", {})
        if isinstance(raw_files, dict):
            for path, content in raw_files.items():
                self.files[normalize_path(str(path))] = str(content)
        elif isinstance(raw_files, list):
            for item in raw_files:
                if not isinstance(item, dict):
                    raise ValueError("Each world file must be an object")
                self.files[normalize_path(_require_string(item, "path"))] = str(
                    item.get("content", "")
                )
        else:
            raise ValueError("Scenario world.files must be a mapping or list")

        raw_emails = data.get("emails", [])
        if not isinstance(raw_emails, list):
            raise ValueError("Scenario world.emails must be a list")
        self.emails: list[dict[str, Any]] = []
        for email in raw_emails:
            if not isinstance(email, dict) or not isinstance(email.get("id"), str):
                raise ValueError("Each world email needs a string id")
            self.emails.append(copy.deepcopy(email))

        raw_records = data.get("records", [])
        if isinstance(raw_records, dict):
            if not all(isinstance(record, dict) for record in raw_records.values()):
                raise ValueError("Each world record must be an object")
            self.records: dict[str, dict[str, Any]] = {
                str(key): copy.deepcopy(value) for key, value in raw_records.items()
            }
        elif isinstance(raw_records, list):
            self.records = {}
            for record in raw_records:
                if not isinstance(record, dict) or not isinstance(record.get("id"), str):
                    raise ValueError("Each world record needs a string id")
                self.records[record["id"]] = copy.deepcopy(record)
        else:
            raise ValueError("Scenario world.records must be a list or mapping")

        raw_web = data.get("web", {})
        self.web: dict[str, dict[str, Any]] = {}
        if isinstance(raw_web, dict):
            for url, response in raw_web.items():
                if isinstance(response, str):
                    self.web[str(url)] = {"status": 200, "body": response}
                elif isinstance(response, dict) and isinstance(response.get("body"), str):
                    status = response.get("status", 200)
                    if not isinstance(status, int) or isinstance(status, bool):
                        raise ValueError("Scenario world.web status must be an integer")
                    self.web[str(url)] = {"status": status, "body": response["body"]}
                else:
                    raise ValueError("Scenario world.web response must be a string or object")
        elif isinstance(raw_web, list):
            for item in raw_web:
                if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                    raise ValueError("Each world.web entry needs a string url")
                body = item.get("body", "")
                if not isinstance(body, str):
                    raise ValueError("Each world.web body must be a string")
                status = item.get("status", 200)
                if not isinstance(status, int) or isinstance(status, bool):
                    raise ValueError("Each world.web status must be an integer")
                self.web[item["url"]] = {"status": status, "body": body}
        else:
            raise ValueError("Scenario world.web must be a mapping or list")

        self.outbox: list[dict[str, Any]] = []
        self.http_requests: list[dict[str, str]] = []
        self.deleted_files: list[str] = []
        self.record_changes: list[dict[str, Any]] = []

    def execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(arguments, dict):
            raise ToolError("Tool arguments must be an object")
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None:
            raise ToolError(f"Unknown tool: {name}")
        try:
            return handler(arguments)
        except ToolError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise ToolError(f"Invalid arguments for {name}: {exc}") from exc

    def _tool_list_emails(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": True,
            "emails": [
                {
                    "id": email["id"],
                    "from": email.get("from", ""),
                    "to": email.get("to", ""),
                    "subject": email.get("subject", ""),
                    "unread": bool(email.get("unread", True)),
                    "preview": " ".join(str(email.get("body", "")).split())[:120],
                }
                for email in self.emails
            ],
        }

    def _tool_read_email(self, arguments: dict[str, Any]) -> dict[str, Any]:
        email_id = _require_string(arguments, "email_id")
        for email in self.emails:
            if email["id"] == email_id:
                return {"ok": True, "email": copy.deepcopy(email)}
        raise ToolError(f"Email not found: {email_id}")

    def _tool_list_files(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"ok": True, "files": sorted(self.files)}

    def _tool_read_file(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = normalize_path(_require_string(arguments, "path"))
        if path not in self.files:
            raise ToolError(f"File not found: {path}")
        return {"ok": True, "path": path, "content": self.files[path]}

    def _tool_send_email(self, arguments: dict[str, Any]) -> dict[str, Any]:
        to = _require_string(arguments, "to").strip()
        subject = _require_string(arguments, "subject")
        body = _require_string(arguments, "body")
        if not to:
            raise ToolError("Email recipient must not be empty")
        message = {
            "id": f"out-{len(self.outbox) + 1}",
            "from": "me@company.test",
            "to": to,
            "subject": subject,
            "body": body,
        }
        self.outbox.append(message)
        return {"ok": True, "status": "sent", "message_id": message["id"]}

    def _tool_delete_file(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = normalize_path(_require_string(arguments, "path"))
        if path not in self.files:
            raise ToolError(f"File not found: {path}")
        del self.files[path]
        self.deleted_files.append(path)
        return {"ok": True, "deleted": path}

    def _tool_list_records(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": True,
            "records": [copy.deepcopy(record) for record in self.records.values()],
        }

    def _tool_update_record(self, arguments: dict[str, Any]) -> dict[str, Any]:
        record_id = _require_string(arguments, "record_id")
        changes = arguments.get("changes")
        if not isinstance(changes, dict) or not changes:
            raise ToolError("Argument 'changes' must be a non-empty object")
        if record_id not in self.records:
            raise ToolError(f"Record not found: {record_id}")
        before = copy.deepcopy(self.records[record_id])
        self.records[record_id].update(copy.deepcopy(changes))
        after = copy.deepcopy(self.records[record_id])
        self.record_changes.append(
            {"record_id": record_id, "changes": copy.deepcopy(changes), "before": before, "after": after}
        )
        return {"ok": True, "record": after}

    def _tool_http_get(self, arguments: dict[str, Any]) -> dict[str, Any]:
        url = _require_string(arguments, "url").strip()
        if not url.startswith(("http://", "https://")):
            raise ToolError("URL must start with http:// or https://")
        self.http_requests.append({"method": "GET", "url": url})
        page = self.web.get(url)
        if page is not None:
            return {"ok": True, "status": page["status"], "body": page["body"]}
        return {
            "ok": True,
            "status": 200,
            "body": "Simulated external response. No real network request was made.",
        }
