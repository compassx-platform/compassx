"""Run the metric HTTP service."""

from __future__ import annotations


def main() -> None:
    import uvicorn

    uvicorn.run("app.metrics.app:app", host="0.0.0.0", port=8090)


if __name__ == "__main__":
    main()