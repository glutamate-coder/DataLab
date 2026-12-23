import threading
from pathlib import Path

from lab.sandbox import isolation


def test_isolation(tmp_path):
    secret = tmp_path / "private.txt"
    secret.write_text("private")
    with isolation(Path("runtime").resolve(), threading.Event(), 60) as (d, run):
        (d / "input").write_text("demo")
        (d / "main.py").write_text(f"""
from pathlib import Path
import sys,traceback
sys.path.insert(0,sys.argv[1])
with open('proof','w') as f:
    try:
        import pandas, scipy.stats, numpy, matplotlib.pyplot, sklearn, statsmodels.api
        print('ok',file=f)
        for path,mode in [('../input','w'),({str(secret)!r},'r')]:
            try: open(path,mode).close()
            except PermissionError: print('blocked',file=f)
    except BaseException:
        traceback.print_exc(file=f)
""")
        run()
        proof = (d / "out/proof").read_text()
        print(proof)
        assert proof.splitlines() == ["ok", "blocked", "blocked"]
        assert (d / "input").read_text() == "demo"
