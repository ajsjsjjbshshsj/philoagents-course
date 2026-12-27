"""Explicit loopback-only preview with no runtime environment or DB credentials."""

from .app import create_app
from .config import AdminConfig
from .repository import DemoAnalyticsRepository
from .seed_demo import generate_demo_data


def demo():
    return create_app(
        AdminConfig(public_origin="http://127.0.0.1:8765"),
        DemoAnalyticsRepository(*generate_demo_data()),
        preview=True,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        demo(), host="127.0.0.1", port=8765, access_log=False, proxy_headers=False
    )
