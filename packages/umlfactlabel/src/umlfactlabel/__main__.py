import sys

from factlabel import cli
from umlfactlabel import UMLCharacterization


def main() -> int:
    return cli.main(UMLCharacterization)


if __name__ == '__main__':
    sys.exit(main())
