"""
As escolhas de quem está usando o bot agora, em memória.

Ir ao banco leva meio segundo, e o botão não pode esperar por isso: a tela muda na hora
com o que está aqui, e gravar() leva a escolha para o banco logo em seguida. Só uma cópia
do bot recebe os toques (regra do Telegram), então a memória dela é sempre a mais atual.
"""
import asyncio
import time
from dataclasses import replace
from weakref import WeakValueDictionary

from src import usuarios

VALIDADE = 600  # segundos até ler do banco de novo

_memoria = {}        # chat_id -> (usuario, quando)
_por_gravar = set()  # chats com escolha que ainda não chegou ao banco
_gravando = WeakValueDictionary()


def guardar(usuario):
    _memoria[usuario.chat_id] = (usuario, time.monotonic())
    return usuario


def esquecer(chat_id):
    _memoria.pop(chat_id, None)
    _por_gravar.discard(chat_id)


async def obter(chat_id):
    """A pessoa, ou None se ela ainda não mandou /start."""
    usuario, quando = _memoria.get(chat_id, (None, 0))
    if usuario and (chat_id in _por_gravar or time.monotonic() - quando < VALIDADE):
        return usuario
    usuario = await asyncio.to_thread(usuarios.obter, chat_id)
    return guardar(usuario) if usuario else None


def trocar(chat_id, **escolhas):
    """Muda na memória. Quem chama precisa chamar gravar() depois."""
    _por_gravar.add(chat_id)
    return guardar(replace(_memoria[chat_id][0], **escolhas))


async def gravar(chat_id):
    """Leva ao banco o estado mais novo. Vários toques seguidos viram uma gravação só."""
    async with _gravando.setdefault(chat_id, asyncio.Lock()):
        if chat_id not in _por_gravar:
            return
        _por_gravar.discard(chat_id)
        try:
            await asyncio.to_thread(usuarios.gravar, _memoria[chat_id][0])
        except Exception:
            esquecer(chat_id)  # a tela mostrava algo que não foi salvo: volta a valer o banco
            raise
