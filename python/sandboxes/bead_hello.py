"""bead cold-start probe using the E2B SDK.

Docs: https://docs.bead.run/e2b-compatibility
"""

from sandboxes.common import load_env, require_key, run_once_wrapper
from sandboxes.e2b_hello import run_probe


def main() -> None:
    load_env()
    run_probe("bead", api_key=require_key("BEAD_API_KEY"), domain="bead.run")


if __name__ == "__main__":
    run_once_wrapper("bead", main)
