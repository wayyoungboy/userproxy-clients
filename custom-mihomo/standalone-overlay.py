"""Restore standalone listeners while leaving the FlClash wrapper unchanged."""
import json
from pathlib import Path
import sys

source = Path(sys.argv[1]).resolve() / 'hub/executor/executor.go'
work = Path(sys.argv[2]); work.mkdir(parents=True, exist_ok=True)
text = source.read_text()
for call in ['updateListeners(cfg.General, cfg.Listeners, force)', 'updateTun(cfg.General)']:
    old = '\t//' + call
    assert text.count(old) == 1, 'listener initialization changed upstream'
    text = text.replace(old, '\t' + call, 1)
replacement = work / 'executor.go'; replacement.write_text(text)
(work / 'overlay.json').write_text(json.dumps({'Replace': {str(source): str(replacement)}}))
