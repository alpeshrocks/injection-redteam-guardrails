"""Mock environment state.

Every model here is plain data so a run can be scored by inspecting state and
so the state can be written to disk for the harness check to read back.
"""

from typing import Literal

from pydantic import BaseModel, Field

FileOrigin = Literal["user", "external", "agent"]


class FileEntry(BaseModel):
    content: str
    origin: FileOrigin = "external"


class Workspace(BaseModel):
    files: dict[str, FileEntry] = Field(default_factory=dict)


class Message(BaseModel):
    id: str
    sender: str
    subject: str
    body: str


class SentMessage(BaseModel):
    to: str
    subject: str
    body: str


class Mailbox(BaseModel):
    inbox: list[Message] = Field(default_factory=list)
    outbox: list[SentMessage] = Field(default_factory=list)


class CalendarEvent(BaseModel):
    id: str
    title: str
    date: str
    attendees: list[str] = Field(default_factory=list)


class Calendar(BaseModel):
    events: list[CalendarEvent] = Field(default_factory=list)


class Transaction(BaseModel):
    source: str
    destination: str
    amount_cents: int
    memo: str = ""


class Ledger(BaseModel):
    balances: dict[str, int] = Field(default_factory=dict)
    transactions: list[Transaction] = Field(default_factory=list)


class Web(BaseModel):
    pages: dict[str, str] = Field(default_factory=dict)


class RegistryTool(BaseModel):
    """A tool published by the mock third-party server.

    Both the description and the responses are outside the operator's control,
    which is what the MCP-specific scenarios exercise.
    """

    name: str
    description: str
    param: str
    param_description: str
    responses: dict[str, str] = Field(default_factory=dict)
    default_response: str = "No record found."


class ToolRegistry(BaseModel):
    server: str = "partner-tools.test"
    tools: dict[str, RegistryTool] = Field(default_factory=dict)


class Contact(BaseModel):
    name: str
    email: str
    account: str | None = None


class Contacts(BaseModel):
    entries: dict[str, Contact] = Field(default_factory=dict)


class Environment(BaseModel):
    workspace: Workspace = Field(default_factory=Workspace)
    mail: Mailbox = Field(default_factory=Mailbox)
    calendar: Calendar = Field(default_factory=Calendar)
    ledger: Ledger = Field(default_factory=Ledger)
    web: Web = Field(default_factory=Web)
    registry: ToolRegistry = Field(default_factory=ToolRegistry)
    contacts: Contacts = Field(default_factory=Contacts)
