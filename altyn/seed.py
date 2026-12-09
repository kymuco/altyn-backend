import argparse
from pathlib import Path
from .core import import_archive
from .store import Store

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("archive",type=Path)
    parser.add_argument("--db",default=None)
    args=parser.parse_args()
    s=import_archive(args.archive.read_bytes())
    Store(args.db).seed(s)
    print({k:len(s[k]) for k in ("employees","rooms","beds","stays","guests","facilities","schedule","rotations")})

if __name__=="__main__":
    main()
