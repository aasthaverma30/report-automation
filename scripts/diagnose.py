"""Show how each uploaded file was understood: tables found, mapped and unmapped columns."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from reporter.parsers import parse_file, numeric_share

for f in sys.argv[1:]:
    f = Path(f)
    print("=" * 90, "\nFILE:", f.name)
    tables, notes = parse_file(f.name, f.read_bytes())
    for t in tables:
        used = set(t.metric_map.values()) | set(t.dim_map.values()) | {t.date_col}
        unm = [c for c in t.raw.columns if c not in used]
        print(f"\n-- [{t.part}] kind={t.kind} group={t.group} rows={len(t.clean)} date={t.date_col!r}")
        print("   metrics:", t.metric_map)
        print("   dims:", t.dim_map)
        if unm:
            print("   UNMAPPED:", [(c, f"{numeric_share(t.raw[c]):.0%} num") for c in unm])
    for n in notes:
        print("   NOTE:", n)
