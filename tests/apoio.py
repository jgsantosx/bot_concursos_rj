from dataclasses import replace
from datetime import timedelta

from src import oportunidades, usuarios
from src.banco import hoje
from src.inteligencia import normalizar_analise
from src.scraper import montar_item


def dia(delta):
    return (hoje() + timedelta(days=delta)).isoformat()


def vaga(nome, uf="RJ", fim=30, salario=5000, titulo=None, **extra):
    return montar_item(titulo or f"Concurso {nome}", f"https://site.com/{nome}", f"Órgão {nome}", [uf],
                       fim=dia(fim) if fim is not None else None, salario=salario, **extra)


def mudar(chat, **escolhas):
    """Troca filtros direto no banco, como o painel faz depois do toque."""
    usuarios.gravar(replace(usuarios.obter(chat), **escolhas))
    return usuarios.obter(chat)


def pessoa(chat, estados=("RJ",), areas=(), salario=0, escolaridades=()):
    usuarios.registrar(chat, chat)
    mudar(chat, estados=tuple(estados), areas=tuple(areas), escolaridades=tuple(escolaridades), salario_minimo=salario)
    return usuarios.concluir_configuracao(chat)


def analise(**campos):
    return normalizar_analise({"resumo": "Resumo", "areas_atuacao": ["Saúde"], **campos})


def analisar_tudo(**campos):
    """Faz o papel da IA para a fila inteira. Devolve os títulos na ordem em que saíram."""
    titulos = []
    while proxima := oportunidades.proxima_para_analisar():
        oportunidades.salvar_analise(proxima.id, analise(**campos), "texto", "teste")
        titulos.append(proxima.titulo)
    return titulos


class BotFalso:
    """Guarda o que foi enviado. erros: {chat_id: [exceções a levantar, uma por envio]}"""
    username = "teste_bot"

    def __init__(self, erros=None):
        self.erros, self.enviadas = erros or {}, []

    async def send_message(self, **mensagem):
        if self.erros.get(mensagem["chat_id"]):
            raise self.erros[mensagem["chat_id"]].pop(0)
        self.enviadas.append(mensagem)

    def para(self, chat):
        return [m["text"] for m in self.enviadas if m["chat_id"] == chat]
