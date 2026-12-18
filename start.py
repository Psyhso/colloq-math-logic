"""Открывает редактор в браузере после запуска локального сервера."""

import asyncio
import webbrowser
from socket import socket

import uvicorn

from verifier.web import app


class LocalServer(uvicorn.Server):
    """Локальный сервер, который открывает редактор после успешного запуска."""

    async def startup(self, sockets: list[socket] | None = None) -> None:
        """Дожидается готовности сервера и открывает браузер в отдельном потоке.

        :param sockets: Заранее открытые сокеты Uvicorn или None для привязки по конфигурации.
        :return: None после запуска и попытки открыть редактор при готовности сервера.
        """
        await super().startup(sockets)
        if self.started:
            url = f"http://{self.config.host}:{self.config.port}/"
            print(f"Open {url}  |  Stop: Ctrl+C", flush=True)
            await asyncio.to_thread(webbrowser.open, url)


if __name__ == "__main__":
    try:
        LocalServer(uvicorn.Config(app, host="127.0.0.1", port=8000)).run()
    except KeyboardInterrupt:
        pass
