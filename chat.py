from dataclasses import dataclass, field
from threading import Lock
from uuid import uuid4

OUTSIDE = "This question is out of the context."
SAMPLE_SUBJECT = "Vegetable chopper"
SAMPLE = (
    "A salesperson said this vegetable chopper can cut raw carrots and that "
    "every part is dishwasher-safe. Can you check those claims?"
)


@dataclass
class Chat:
    guard: Lock = field(default_factory=Lock)
    subject: str = ""
    opening: str = ""
    choices: list[str] = field(default_factory=list)
    revision: str = ""
    opening_pending: bool = False
    history: list = field(default_factory=list)


class Chats:
    def __init__(self):
        self.sessions = {}
        self.guard = Lock()

    def handle(self, data, propose, scope, answer):
        action = data.get("action")
        chat_id = data.get("chat")
        if action == "open":
            with self.guard:
                if len(self.sessions) >= 500:
                    raise ValueError("Too many open chats. Restart Honest Lens to clear them.")
                chat_id = uuid4().hex
                self.sessions[chat_id] = Chat()
            return {"chat": chat_id, "subject": ""}
        with self.guard:
            chat = self.sessions.get(chat_id) if isinstance(chat_id, str) else None
        if not chat:
            raise ValueError("This chat is unavailable. Start a new chat.")
        with chat.guard:
            result = self.turn(chat, action, data, propose, scope, answer)
            return {"chat": chat_id, "subject": chat.subject, **result}

    def turn(self, chat, action, data, propose, scope, answer):
        if chat.subject:
            if (action == "confirm" and data.get("revision") == chat.revision
                    and data.get("subject") == chat.subject):
                return {}
            if action == "research_opening" and chat.opening_pending:
                result = self.respond(chat, chat.opening, scope, answer, opening=True)
                chat.opening_pending = False
                return result
            if action != "message":
                return {"reply": OUTSIDE}
            return self.respond(chat, self.read(data, "message", 8000), scope, answer)
        if action == "confirm":
            selected = data.get("subject")
            if data.get("revision") != chat.revision or selected not in chat.choices:
                raise ValueError("Choose one of the current suggestions.")
            chat.subject = selected
            chat.opening_pending = True
            return {}
        if action == "begin":
            opening = self.read(data, "message", 8000)
        elif action == "clarify" and chat.opening and not chat.choices:
            if data.get("revision") != chat.revision:
                raise ValueError("Answer the current clarification.")
            detail = self.read(data, "message", 8000)
            opening = f"{chat.opening}\n\nClarification: {detail}"
            if len(opening) > 8000:
                raise ValueError("Rephrase your opening message in up to 8,000 characters.")
        else:
            raise ValueError("Start by describing what you heard.")
        chat.choices = propose(opening)
        chat.opening = opening
        chat.revision = uuid4().hex
        return {"choices": chat.choices, "revision": chat.revision}

    def respond(self, chat, message, scope, answer, opening=False):
        if scope is None:
            if chat.subject.casefold() == SAMPLE_SUBJECT.casefold() and message == SAMPLE:
                return {"reply": (
                    "Raw carrots — unverified. Check the exact model’s supported ingredients and piece sizes.\n\n"
                    "Dishwasher-safe — unverified. Ask for separate cleaning instructions for the lid, bowl, and blades.\n\n"
                    "This example uses no live evidence. Share the model number in live mode to check both claims."
                )}
            if opening or message.strip("?.! ").casefold() == chat.subject.casefold():
                return {"reply": "Live transcription and research require an OpenAI API key."}
            return {"reply": OUTSIDE}
        context = {"subject": chat.subject, "history": chat.history, "message": message}
        decision = scope({**context, "original_opening": chat.opening})
        if decision["kind"] == "outside":
            return {"reply": OUTSIDE}
        if decision["kind"] == "clarify":
            question = decision["request"]
            chat.history = (chat.history + [{
                "user": decision.get("context", "")[:2000],
                "assistant": question[:2000],
            }])[-8:]
            return {"reply": question}
        # Research receives only the scoped rewrite. Rejected messages stay out of history.
        result = answer({**context, "message": decision["request"],
                         "guidance": decision["kind"] == "guidance"})
        chat.history = (chat.history + [{
            "user": decision["request"][:2000],
            "assistant": " ".join(part["text"] for part in result["live"])[:4000],
        }])[-8:]
        return result

    @staticmethod
    def read(data, key, limit):
        value = data.get(key)
        if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
            raise ValueError(f"Enter {key} text of up to {limit:,} characters.")
        return " ".join(value.split()) if key == "subject" else value.strip()
