"""Explicit allow-list for up to three facilities administrators."""
import json
import os
from pathlib import Path
from uuid import UUID


def tech_ids():
    path = Path(os.environ.get('NEAM_STAFF_CONFIG', str(Path(__file__).with_name('staff.json'))))
    if not path.exists():
        return set()
    values = json.loads(path.read_text(encoding='utf-8-sig'))['tech_admin_object_ids']
    if not isinstance(values, list) or len(values) > 3:
        raise ValueError('staff.json: укажите не более трёх Object ID')
    ids = {str(UUID(value)) for value in values}
    if len(ids) != len(values):
        raise ValueError('staff.json: Object ID должны быть разными')
    return ids


def tech_allowed(user_id):
    return user_id.rsplit(':', 1)[-1] in tech_ids()
