"""vCard 纯函数层。"""

from meridian.formats.vcard.canonical import canonical_bytes
from meridian.formats.vcard.merge import compat_project, merge
from meridian.formats.vcard.parse import ParsedContact, digits_only, parse
from meridian.formats.vcard.select import select_props
from meridian.formats.vcard.serialize import serialize
from meridian.formats.vcard.version import to_version

__all__ = [
    "ParsedContact",
    "canonical_bytes",
    "compat_project",
    "digits_only",
    "merge",
    "parse",
    "select_props",
    "serialize",
    "to_version",
]
