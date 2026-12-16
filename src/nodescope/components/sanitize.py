import re

CONTROL = re.compile(
    r"\x1b\[[0-9;?]*[A-Za-z]|\r|[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]"
)


def clean(s, size=260):
    s = CONTROL.sub("", str(s or ""))
    s = re.sub(r"(?i)(?:https?|socks5)://[^/\s@]+@", "[代理]@", s)
    s = re.sub(r"(?i)\b(?:token|password|secret|uuid)=\S+", "[隐藏]", s)
    return s.strip()[:size]
