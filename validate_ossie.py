"""Validate the generated document against a pinned upstream development schema."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen
from jsonschema import Draft202012Validator

REV = 'ea92bb72733e9adf9ec3b1be3b213986422ad3df'
URL = f'https://raw.githubusercontent.com/apache/ossie/{REV}/core-spec/ossie-schema.json'
DIGEST = 'b19c09a4f917130f0027e97904497cf72fd643e6c88d4d7631c7f36f0862e244'

if __name__ == '__main__':
    with urlopen(URL, timeout=30) as response:
        schema = response.read()
    if hashlib.sha256(schema).hexdigest() != DIGEST:
        raise SystemExit('스키마 체크섬 불일치')
    Draft202012Validator(json.loads(schema)).validate(json.loads(Path('build/ossie.json').read_text()))
    print('Apache Ossie schema OK', REV)
