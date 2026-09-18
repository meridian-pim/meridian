"""sync-token 覆盖层后缀编解码。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest

from meridian.core.errors import InvalidSyncTokenError
from meridian.db.models.collection import DavCollection
from meridian.domain.sync_journal.service import TOKEN_PREFIX, SyncJournalService

pytestmark = pytest.mark.unit


def _collection(*, collection_id: int = 4, min_valid_seq: int = 0) -> DavCollection:
    return cast(DavCollection, SimpleNamespace(id=collection_id, min_valid_seq=min_valid_seq))


def test_encode_without_overlay_matches_legacy() -> None:
    journal = SyncJournalService()
    assert journal.encode(4, 9) == f"{TOKEN_PREFIX}/4/9"


def test_encode_overlay_and_after_href() -> None:
    journal = SyncJournalService()
    token = journal.encode(4, 9, overlay_rev=3, after_href="b.ics")
    assert token == f"{TOKEN_PREFIX}/4/9/o/3/after/b.ics"
    seq, after, overlay_rev = journal.decode_overlay_parts(token, _collection())
    assert seq == 9
    assert after == "b.ics"
    assert overlay_rev == 3


def test_decode_ignores_overlay_for_journal_seq() -> None:
    journal = SyncJournalService()
    token = journal.encode(4, 12, overlay_rev=8)
    assert journal.decode_parts(token, _collection()) == (12, None)


def test_decode_legacy_after_href_still_works() -> None:
    journal = SyncJournalService()
    token = f"{TOKEN_PREFIX}/4/2/after/a.ics"
    seq, after, overlay_rev = journal.decode_overlay_parts(token, _collection())
    assert seq == 2
    assert after == "a.ics"
    assert overlay_rev is None


def test_decode_rejects_junk_overlay_suffix() -> None:
    journal = SyncJournalService()
    with pytest.raises(InvalidSyncTokenError):
        journal.decode_overlay_parts(f"{TOKEN_PREFIX}/4/1/o/x", _collection())
