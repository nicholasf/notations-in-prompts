"""The programme task's index of sub-tasks must agree with the task files on disk."""

import re
import tomllib
from pathlib import Path

TASKS = Path(__file__).resolve().parents[1] / 'tasks'


def programmes():
    for path in sorted(TASKS.glob('*/*.toml')):
        task = tomllib.loads(path.read_text())
        if task.get('sub_tasks'):
            yield path, task


def test_every_sub_task_entry_points_at_a_real_file_in_the_right_state():
    problems = []
    for path, programme in programmes():
        for entry in programme['sub_tasks']:
            target = (path.parent / entry['path']).resolve()
            if not target.exists():
                problems.append(f"{entry['slug']}: {entry['path']} does not exist")
                continue
            status = tomllib.loads(target.read_text())['status']
            if entry['done'] != (status == 'completed'):
                problems.append(f"{entry['slug']}: done = {entry['done']} but status is {status}")
            if target.parent.name != re.sub(r'_.*', '', status) and status in ('completed', 'deprecated'):
                problems.append(f"{entry['slug']}: status {status} but file is in {target.parent.name}/")
    assert problems == []
