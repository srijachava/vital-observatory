"""Check tracked source for forbidden artifacts and common credential formats."""
import re
import subprocess
from pathlib import PurePosixPath

files = subprocess.check_output(['git', 'ls-files', '-z']).decode().split('\0')
patterns = [
    rb'gh[pousr]_[A-Za-z0-9]{30,}',
    rb'sb_(?:secret|publishable)_[A-Za-z0-9_-]{15,}',
    rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
    rb'AKIA[0-9A-Z]{16}',
]
findings = []
for filename in filter(None, files):
    path = PurePosixPath(filename)
    forbidden = (
        filename.startswith(('data/', 'outputs/', '.venv/', 'sites/', 'web/dist/', 'web/node_modules/', 'web/.vercel/'))
        or path.suffix.lower() in {'.pdf', '.parquet', '.vital', '.joblib', '.pkl', '.pem', '.key'}
        or (path.name.startswith('.env') and path.name != '.env.example')
        or filename == 'web/src/project-config.json'
    )
    content = subprocess.check_output(['git', 'show', ':' + filename])
    if forbidden or any(re.search(pattern, content) for pattern in patterns):
        findings.append(filename)
if findings:
    raise SystemExit('Review forbidden artifacts or credential patterns in: ' + ', '.join(findings))
print('Tracked-source privacy checks passed. Pattern checks do not replace manual review.')
