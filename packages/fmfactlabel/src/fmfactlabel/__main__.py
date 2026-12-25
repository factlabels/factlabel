import sys

from factlabel import cli
from fmfactlabel import FMCharacterization


def main() -> int:
    return cli.main(FMCharacterization)


if __name__ == '__main__':
    sys.exit(main())
