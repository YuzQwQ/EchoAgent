"""Runtime identity shared by policy and desktop code, without configuration I/O."""
from enum import Enum


class RuntimeMode(str, Enum):
    CHAT = "chat"
    OBSERVER = "observer"
    BACKGROUND = "background"
