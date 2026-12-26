"""Deterministic reproduction of a check-then-act race vs the atomic fix."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from tempfile import TemporaryDirectory
from pathlib import Path
from leadrelay.db import DB

def main():
    seen=set()
    barrier=Barrier(2)
    unsafe_sends=[]
    def unsafe(i):
        if "same-id" not in seen:
            barrier.wait() # both requests observed the ID as absent
            seen.add("same-id")
            unsafe_sends.append(i)
    with ThreadPoolExecutor(max_workers=2) as pool: list(pool.map(unsafe,range(2)))
    print("Naive check-then-act: ",len(unsafe_sends),"replies would be sent.")
    with TemporaryDirectory() as tmp:
        db=DB("sqlite:///"+str(Path(tmp)/"demo.sqlite3"))
        db.init()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(lambda _:db.receive("same-id","+12025550101","auto"),range(2)))
        print("Atomic unique constraint:",result)
        assert result.count("queued")==1 and result.count("duplicate")==1
        print("PASS: only one message is queued.")
if __name__=="__main__": main()
