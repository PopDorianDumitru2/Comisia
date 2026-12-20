"""COMISIA_TEST_LEDGER=memory rulează aceleași teste pe registrul Firestore (în memorie);
=firestore, pe Firestore adevărat, în colecții de test cu prefix unic."""
import os
import uuid

import pytest

from comisia_live import billing
from comisia_live.firestore_ledger import FirestoreLedger, GoogleStore, MemoryStore

BACKEND = os.getenv("COMISIA_TEST_LEDGER", "sqlite")
PREFIXES = []


def _ledger(path, trials_per_day=40, clock=None):
    kwargs = {"trials_per_day": trials_per_day, **({"clock": clock} if clock else {})}
    if BACKEND == "memory":
        return FirestoreLedger(MemoryStore(), **kwargs)
    prefix = f"test_{uuid.uuid4().hex[:8]}_"
    PREFIXES.append(prefix)
    return FirestoreLedger(GoogleStore(os.environ["COMISIA_FIRESTORE_PROJECT"], prefix=prefix), **kwargs)


if BACKEND != "sqlite":
    billing.Ledger = _ledger


@pytest.fixture(scope="session", autouse=True)
def _cleanup():
    yield
    if PREFIXES:  # șterge colecțiile de test din Firestore
        client = GoogleStore(os.environ["COMISIA_FIRESTORE_PROJECT"]).client
        for collection in client.collections():
            if any(collection.id.startswith(p) for p in PREFIXES):
                client.recursive_delete(collection)
