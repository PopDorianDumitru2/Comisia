"""Dă simulări fără plată: pentru testeri sau ca despăgubire.

    py -3.12 tools/give_sessions.py 1                        # cod nou, o simulare
    py -3.12 tools/give_sessions.py 2 ABCD-EFGH-JKMN-PQRS    # două în plus la un cod

Se rulează cu configurarea serverului (COMISIA_FIRESTORE_PROJECT sau COMISIA_DATA_DIR).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from comisia_live.billing import clean_code, new_code  # noqa: E402
from comisia_live.firestore_ledger import open_ledger  # noqa: E402
from comisia_live.config import Settings  # noqa: E402

if len(sys.argv) < 2 or not sys.argv[1].isdecimal() or not 1 <= int(sys.argv[1]) <= 50:
    sys.exit(__doc__)
code = clean_code(sys.argv[2]) if len(sys.argv) > 2 else new_code()
if not code:
    sys.exit("Cod greșit.")
open_ledger(Settings.from_env()).grant(code, int(sys.argv[1]))
print(f"{sys.argv[1]} simulări la codul {code}")
