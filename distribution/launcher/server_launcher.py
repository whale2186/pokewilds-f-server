"""Entry point for the server-only binary."""
from launcher import main

if __name__ == '__main__':
    raise SystemExit(main('server'))
