"""Context-specific encoders for untrusted repository metadata."""

import hashlib
import json
import re
import unicodedata
from urllib.parse import quote


def visible(value: object) -> str:
    text = str(value)
    output = []
    for char in text:
        codepoint = ord(char)
        category = unicodedata.category(char)
        if category.startswith("C") or category in {"Zl", "Zp"}:
            if codepoint <= 0xFF:
                output.append("\\x%02x" % codepoint)
            elif codepoint <= 0xFFFF:
                output.append("\\u%04x" % codepoint)
            else:
                output.append("\\U%08x" % codepoint)
        else:
            output.append(char)
    return "".join(output)


def md_text(value: object) -> str:
    text = visible(value)
    return re.sub(r"([\\`*{}\[\]()<>#+!_|])", r"\\\1", text)


def md_code(value: object) -> str:
    text = visible(value).replace("`", "&#96;").replace("|", "&#124;")
    return "`%s`" % text


def md_link(path: str, line: int) -> str:
    label = md_text("%s:%d" % (visible(path), line))
    destination = quote(visible(path), safe="/-._~")
    return "[%s](%s#L%d)" % (label, destination, line)


def mermaid_node_id(path: str) -> str:
    return "n_" + hashlib.sha256(path.encode("utf-8", errors="surrogatepass")).hexdigest()[:16]


def mermaid_label(path: str) -> str:
    return json.dumps(visible(path), ensure_ascii=True)
