"""Dashboard server entry point for local and hosted deployments."""
import os

import uvicorn

from .config import data_directory


def main() -> None:
    if os.getenv("DROP_ROOT") == "1":
        if os.name != "posix" or os.geteuid() != 0:
            raise RuntimeError("DROP_ROOT requires a root process on POSIX")
        directory = data_directory()
        directory.mkdir(parents=True, exist_ok=True)
        os.chown(directory, 10001, 10001)
        os.setgroups([])
        os.setgid(10001)
        os.setuid(10001)
    port = int(os.getenv("PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be between 1 and 65535")
    uvicorn.run(
        "src.dashboard:app",
        host="0.0.0.0",
        port=port,
        workers=1,
        proxy_headers=True,
        forwarded_allow_ips=os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1"),
    )


if __name__ == "__main__":
    main()
