"""Work in other processes, to use all the cores of the computer."""
import asyncio
import gc
import multiprocessing
import sys
from typing import Any, Callable

from .exceptions import FactLabelError


def available() -> bool:
    """Only with fork: starting a process is immediate, and the scripts that use this package
    need no `if __name__ == '__main__'`. There are no processes in a browser."""
    return (sys.platform != 'emscripten'
            and 'fork' in multiprocessing.get_all_start_methods()
            and not multiprocessing.current_process().daemon)


async def run(task: Callable[..., Any], *args: Any) -> Any:
    """The result of the task in a new process, that is stopped if this is cancelled."""
    context = multiprocessing.get_context('fork')
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_work, args=(sender, task, args), daemon=True)
    process.start()
    sender.close()
    pause = 0.001
    try:
        while not receiver.poll():
            await asyncio.sleep(pause)
            pause = min(pause * 2, 0.01)
        done, result = receiver.recv()
    except EOFError:
        raise FactLabelError('The process that analysed the model ended unexpectedly.') from None
    finally:
        process.kill()
        process.join()
        receiver.close()
    if not done:
        raise FactLabelError(result)
    return result


def _work(sender: Any, task: Callable[..., Any], args: tuple[Any, ...]) -> None:
    gc.disable()  # the process is about to end
    try:
        answer = (True, task(*args))
    except Exception as error:
        answer = (False, str(error))
    sender.send(answer)
    sender.close()
