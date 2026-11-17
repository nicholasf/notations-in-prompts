"""python -m dataset_skill hook session-start|prompt [--format text|claude]"""

import sys

from .hooks import USAGE, main

if __name__ == '__main__':
    if sys.argv[1:2] != ['hook']:
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[2:]))
