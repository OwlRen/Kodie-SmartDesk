"""Adapta operações de I/O síncronas ao event loop sem bloqueá-lo."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, TypeVar

T = TypeVar("T")
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="smartdesk-io")


async def run_blocking(function: Callable[..., T], *args: object) -> T:
    """Executa uma operação bloqueante sem parar o event loop.

    O executor tem concorrência limitada. Polling do future também contorna runtimes
    nos quais callbacks de conclusão não são entregues corretamente ao event loop.
    """
    future = _EXECUTOR.submit(function, *args)
    while not future.done():
        await asyncio.sleep(0.005)
    return future.result()
