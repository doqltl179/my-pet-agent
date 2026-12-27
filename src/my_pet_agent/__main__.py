"""Entry point. The voice processes import this module again, so it must stay light."""

import sys


def main() -> None:
    from my_pet_agent.app import run

    sys.exit(run())


if __name__ == "__main__":
    main()
