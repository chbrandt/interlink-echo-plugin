import uvicorn

from .config import config


def main():
    uvicorn.run(
        "interlink_echo_plugin:app",
        host="0.0.0.0",
        port=int(config.sidecar_port),
    )


if __name__ == "__main__":
    main()
