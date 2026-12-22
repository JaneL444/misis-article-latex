"""Read the transaction CSV from its raw or gzip-compressed representation."""
from pathlib import Path
import gzip

def open_measurements(directory: Path):
    raw=directory/'measurements.csv'
    if raw.exists():
        return raw.open('rt',encoding='utf-8',newline='')
    return gzip.open(directory/'measurements.csv.gz','rt',encoding='utf-8',newline='')
