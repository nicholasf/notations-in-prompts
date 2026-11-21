"""python -m sqlite_tool resolve <notation> | definition

resolve   prints what the tool returns for the notation; exit status 0 when it resolved, 1 when
          it could not be (the text says why). The database is SQLITE_TOOL_DB;
          SQLITE_TOOL_INSTRUCTION=role starts the text with an instruction line.
definition prints the tool's name, description and parameters as JSON.
"""

import json
import os
import sys

from .definition import definition
from .resolve import DB_VARIABLE, INSTRUCTION_VARIABLE, resolve

USAGE = 'usage: python -m sqlite_tool resolve <notation> | definition'


def main(argv: list[str]) -> int:
    if argv == ['definition']:
        print(json.dumps(definition(), indent=2))
        return 0
    if len(argv) == 2 and argv[0] == 'resolve':
        result = resolve(argv[1], os.environ.get(DB_VARIABLE), os.environ.get(INSTRUCTION_VARIABLE) or 'off')
        print(result.text)
        return 0 if result.ok else 1
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
