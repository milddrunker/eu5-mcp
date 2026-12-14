from pathlib import Path

from .eu5 import COMMANDS, read_state

NAME = "eu5-mcp"
DESCRIPTION = "Europa Universalis V. Structured save summary (possibly older than the live UI) plus guarded foreground controls."
EXES = {"eu5.exe"}


def options(parser):
    parser.add_argument("--save", type=Path, help="Trusted .eu5 file or save directory")
    parser.add_argument("--country", help="Country tag or numeric ID, defaults to the player")


def configure(args):
    if args.country and not args.save:
        raise ValueError("--country requires --save")
    return COMMANDS, (lambda: read_state(args.save, args.country)) if args.save else None, None
