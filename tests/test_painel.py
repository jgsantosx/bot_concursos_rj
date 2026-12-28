import asyncio
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from telegram import BotDescription, BotName, BotShortDescription, Update
from telegram.error import RetryAfter
from telegram.ext import ApplicationBuilder
from telegram.request import BaseRequest

import main
from apoio import analisar_tudo, pessoa, vaga
from src import menu, oportunidades, sessao, usuarios
from src.notificador import onde

ADMIN, ANA, BETO = 42, 101, 102
pytestmark = pytest.mark.filterwarnings("ignore:Tasks created via")


class TelegramFalso(BaseRequest):
    """Faz o papel da API do Telegram e guarda o que o bot respondeu."""
    read_timeout = 1

    def __init__(self, recusar=None):
        self.respostas, self.recusar = [], recusar or {}  # recusar: {método: [erros, um por chamada]}

    async def initialize(self): pass
    async def shutdown(self): pass

    async def do_request(self, url, method, request_data=None, **_):
        metodo, dados = url.rsplit("/", 1)[1], request_data.parameters if request_data else {}
        resultado = True
        if metodo == "getMe":
            resultado = {"id": 1, "is_bot": True, "first_name": "Bot", "username": "teste_bot"}
        elif self.recusar.get(metodo):
            return 400, json.dumps({"ok": False, "error_code": 400, "description": self.recusar[metodo].pop(0)}).encode()
        elif metodo == "deleteMessage":
            self.respostas.append((metodo, dados))
        elif metodo in ("sendMessage", "editMessageText", "editMessageReplyMarkup"):
            self.respostas.append((metodo, dados))
            resultado = {"message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"}, "text": "ok"}
        elif metodo == "answerCallbackQuery" and dados.get("text"):
            self.respostas.append((metodo, dados))
        return 200, json.dumps({"ok": True, "result": resultado}).encode()


class Pergunta(str):
    """Texto digitado como resposta à pergunta do salário."""


def evento(numero, passo, chat=ANA, tipo="private", teclado=None):
    """Uma mensagem ou um toque ('clique:uf:RJ') no formato em que o Telegram entrega."""
    quem = {"id": chat, "is_bot": False, "first_name": "X"}
    mensagem = {"message_id": numero + 1, "date": int(datetime.now(timezone.utc).timestamp()),
                "chat": {"id": chat, "type": tipo}, "from": quem, "text": passo}
    if passo.startswith("clique:"):
        if teclado:
            mensagem["reply_markup"] = teclado
        return {"update_id": numero, "callback_query": {"id": "1", "from": quem, "chat_instance": "1", "message": mensagem,
                                                        "data": passo.removeprefix("clique:")}}
    if passo.startswith("/"):
        mensagem["entities"] = [{"type": "bot_command", "offset": 0, "length": len(passo.split()[0])}]
    if isinstance(passo, Pergunta):
        mensagem["reply_to_message"] = {**mensagem, "message_id": 900, "text": main.PERGUNTA_SALARIO}
    return {"update_id": numero, "message": mensagem}


def aplicacao(api):
    return main.montar_aplicacao(ApplicationBuilder().token("123:teste").request(api).get_updates_request(TelegramFalso()))


def conversar(*passos, chat=ANA, tipo="private", recusar=None):
    """
    Passa mensagens e toques pela aplicação real, com o bot recém-ligado. Devolve os textos
    das respostas; em conversar.telas ficam (método, texto, {botão: ação}) de cada uma.
    """
    api, teclado = TelegramFalso(recusar), None
    sessao._memoria.clear()

    async def cena():
        nonlocal teclado
        async with aplicacao(api) as app:
            for i, passo in enumerate(passos):
                await app.process_update(Update.de_json(evento(i, passo, chat, tipo, teclado), app.bot))
                await asyncio.gather(*(t for t in asyncio.all_tasks() if t is not asyncio.current_task()))
                for _, dados in api.respostas:
                    if "inline_keyboard" in str(dados.get("reply_markup")):
                        teclado = _json(dados["reply_markup"])

    asyncio.run(cena())
    conversar.telas = [(metodo, dados.get("text", ""), _acoes(dados)) for metodo, dados in api.respostas]
    return [texto for _, texto, _ in conversar.telas]


def _json(valor):
    return json.loads(valor) if isinstance(valor, str) else valor


def _acoes(dados):
    linhas = (_json(dados.get("reply_markup")) or {}).get("inline_keyboard", [])
    return {b["text"]: b.get("callback_data") or b.get("url") for linha in linhas for b in linha}


def test_cadastro_completo_em_uma_mensagem_so():
    respostas = conversar("/start", "clique:uf:ok", "clique:uf:RJ", "clique:uf:SP", "clique:uf:SP", "clique:uf:ok",
                          "clique:ar:ti", "clique:ar:saude", "clique:ar:ok", "clique:ir:ar", "clique:ar:ok",
                          "clique:es:superior", "clique:es:ok", "clique:sal:3000")
    texto = "".join(respostas)
    assert "Escolha pelo menos um estado" in texto and all(f"Passo {n} de 4" in texto for n in (1, 2, 3, 4))
    metodos = [metodo for metodo, *_ in conversar.telas]
    assert metodos.count("sendMessage") == 2 and "Tudo pronto" in respostas[-2] and metodos[-1] == "deleteMessage"
    ana = usuarios.obter(ANA)
    assert (ana.estados, ana.areas, ana.escolaridades, ana.salario_minimo) == (("RJ",), ("ti", "saude"), ("superior",), 3000.0)
    assert ana.configurado and ana.recebe_alertas and not ana.admin


def test_digitar_o_salario_no_cadastro_basta():
    respostas = conversar("/start", "clique:uf:RJ", "clique:uf:ok", "clique:ar:ok", "clique:es:ok", "abc", "4.500")
    assert "Não entendi o valor" in respostas[-2] and "R$ 4.500" in respostas[-1]
    assert usuarios.obter(ANA).salario_minimo == 4500 and usuarios.obter(ANA).configurado


def test_salario_antes_da_hora_volta_para_os_estados():
    assert "Quais estados" in conversar("/start", "/salario 4000")[-1]
    assert not usuarios.obter(ANA).configurado


def test_quem_parou_no_meio_continua():
    assert "Quais áreas" in conversar("/start", "clique:uf:RJ", "/vagas")[-1]


def test_mudar_filtros_depois_do_cadastro():
    pessoa(ANA, areas=("ti",))
    respostas = conversar("/salario 4.500,50", menu.AREAS_BT, "clique:ar:todas", "clique:ar:ok",
                          "clique:ir:sal", "clique:sal:outro", Pergunta("3500.00"), "clique:alertas:0", "clique:alertas:0")
    assert "R$ 4.500,50" in respostas[0] and "pausados" in respostas[-1] and "R$ 3.500" in respostas[-1]
    assert "Todas" in respostas[-1] and "Rio de Janeiro" in respostas[-1]
    ana = usuarios.obter(ANA)
    assert (ana.areas, ana.salario_minimo, ana.recebe_alertas) == ((), 3500.0, False)


def test_teclado_antigo_continua_funcionando():
    pessoa(ANA)
    respostas = conversar("📍 Estados", "🎯 Áreas", "💰 Salário", "⏯️ Pausar/Retomar", "⚙️ Meu perfil", "🔎 Ver vagas abertas")
    for esperado, resposta in zip(("Quais estados", "Quais áreas", "salário mínimo", "pausados", "SEUS FILTROS", "Nenhuma vaga"), respostas):
        assert esperado in resposta


@pytest.mark.parametrize("valor", ["abc", "-5", "inf", "99999999999"])
def test_salario_invalido(valor):
    pessoa(ANA, salario=2000)
    assert "Não entendi" in conversar(f"/salario {valor}")[0]
    assert usuarios.obter(ANA).salario_minimo == 2000


def test_lista_abre_a_vaga_e_volta_na_mesma_mensagem():
    pessoa(ANA)
    oportunidades.salvar_coleta("pci:sudeste", [vaga(f"v{i}", fim=i + 1) for i in range(7)] + [vaga("vencida", fim=-1)])
    assert "Lendo mais 7" in conversar("/vagas")[0]
    analisar_tudo(link_inscricao="www.banca.com.br")
    conversar(menu.VER_VAGAS)
    _, texto, botoes = conversar.telas[0]
    assert "7 vagas abertas" in texto and "1 a 5" in texto and "falta 1 dia" in texto and "vencida" not in texto
    assert list(botoes) == ["1", "2", "3", "4", "5", "Próximas ➡️"]

    conversar(f"clique:{botoes['Próximas ➡️']}")
    metodo, texto, botoes = conversar.telas[0]
    assert metodo == "editMessageText" and "Órgão v6" in texto and list(botoes) == ["6", "7", "⬅️ Anteriores"]

    conversar(f"clique:{botoes['7']}")
    metodo, texto, botoes = conversar.telas[0]
    assert metodo == "editMessageText" and "VAGA ABERTA" in texto and "Concurso v6" in texto
    assert botoes["📝 Site da banca"] == "https://www.banca.com.br" and botoes["⬅️ Voltar para a lista"] == "li:5"


@pytest.mark.parametrize("estados, esperado", [
    (("BR",), "Nacional"), ((), "Nacional"), (("BR", "RJ", "MG"), "RJ/MG"), (("AC", "AL", "AM", "AP", "BA"), "AC/AL/AM +2")])
def test_local_da_vaga(estados, esperado):
    assert onde(SimpleNamespace(estados=estados), limite=3) == esperado


def test_link_da_banca_recusado_abre_a_vaga_sem_ele():
    ana = pessoa(ANA)
    oportunidades.salvar_coleta("pci:sudeste", [vaga("x")])
    analisar_tudo(link_inscricao="www.banca.com.br")
    alvo = oportunidades.listar(ana.id).vagas[0].id
    conversar(f"clique:vg:{alvo}:li:0", recusar={"editMessageText": ["Bad Request: BUTTON_URL_INVALID"]})
    assert len(conversar.telas) == 1 and "📝 Site da banca" not in conversar.telas[0][2]
    assert "rg%C3%A3o+x" in conversar.telas[0][2]["🔎 Procurar inscrição"]


def test_vaga_que_encerrou_com_a_lista_aberta():
    ana = pessoa(ANA)
    oportunidades.salvar_coleta("pci:sudeste", [vaga("x")])
    analisar_tudo()
    alvo = oportunidades.listar(ana.id).vagas[0].id
    oportunidades.salvar_coleta("pci:sudeste", [])
    assert "já encerraram" in "".join(conversar(f"clique:vg:{alvo}:li:0"))
    assert "já encerraram" in conversar(f"clique:fav:{alvo}:1")[0]
    assert oportunidades.listar_salvas(ana.id).total == 0


def test_salvar_e_tirar_das_salvas():
    ana = pessoa(ANA)
    beto = pessoa(BETO)
    oportunidades.salvar_coleta("pci:sudeste", [vaga("x", fim=30), vaga("y", fim=2)])
    analisar_tudo()
    y, x = (v.id for v in oportunidades.listar(ana.id).vagas)
    assert "Nenhuma vaga salva" in conversar("/salvas")[0]

    respostas = conversar(f"clique:vg:{x}:li:0", f"clique:fav:{x}:1", f"clique:fav:{x}:1", menu.SALVAS_BT)
    assert "3 dias antes" in "".join(respostas) and "1 vaga salva" in respostas[-1]
    assert any("✅ Salva (toque para tirar)" in botoes and "⬅️ Voltar para a lista" in botoes for *_, botoes in conversar.telas)
    assert "amanhã" in "".join(conversar(f"clique:fav:{y}:1"))
    assert "⭐" in conversar("/vagas")[0]
    assert oportunidades.listar_salvas(ana.id).total == 2 and oportunidades.listar_salvas(beto.id).total == 0

    conversar(f"clique:fav:{x}:0")
    assert [v.id for v in oportunidades.listar_salvas(ana.id).vagas] == [y]


def test_uma_pessoa_nao_mexe_na_outra():
    pessoa(ANA, areas=("ti",))
    antes = pessoa(BETO, estados=("SP",), salario=1000)
    conversar("/salario 9000", "clique:uf:AC", "clique:ar:todas", "clique:es:medio", "/pausar", "/excluir_conta",
              "clique:excluir:sim")
    assert usuarios.obter(ANA) is None and usuarios.obter(BETO) == antes


def test_excluir_apaga_tudo_e_cancelar_nao():
    pessoa(ANA)
    conversar("/excluir_conta", "clique:excluir:nao")
    assert usuarios.obter(ANA)
    assert "apagados" in conversar("clique:excluir:sim")[-1]
    assert usuarios.obter(ANA) is None
    assert "/start" in conversar("clique:uf:RJ", "/perfil")[-1]


def test_admin_so_para_o_dono():
    pessoa(ANA)
    assert conversar("/admin") == []
    assert "Usuários: 1 (1 recebendo" in conversar("/admin", chat=ADMIN)[0]


def test_grupo_e_ignorado():
    assert conversar("/start", "/vagas", "oi", chat=-100123, tipo="group") == []
    assert "/start" in conversar("oi")[0]


# --- Buscar, compartilhar, descartar e alertas ---
def ids(chat):
    return {v.orgao.removeprefix("Órgão "): v.id for v in oportunidades.listar(usuarios.obter(chat).id).vagas}


def test_qualquer_texto_e_busca_com_paginas_que_sobrevivem_a_reinicio():
    pessoa(ANA, estados=("SP",))
    oportunidades.salvar_coleta("pci:sudeste", [vaga(f"v{i}", fim=i + 1, titulo=f"Prefeitura {i} de Niterói") for i in range(7)])
    assert "O que você procura" in conversar(menu.BUSCAR_BT)[0] and "O que você procura" in conversar("?!")[0]
    respostas = conversar("/buscar niterói", "prefeitura niterói")
    assert all("7 concursos abertos com" in r for r in respostas)
    proxima = conversar.telas[1][2]["Próximas ➡️"]
    conversar(f"clique:{proxima}")  # conversar() começa com o bot recém-ligado
    metodo, texto, botoes = conversar.telas[0]
    assert metodo == "editMessageText" and "6 a 7" in texto
    conversar(f"clique:{botoes['7']}")
    _, texto, botoes = conversar.telas[0]
    assert "Ainda não li esta vaga" in texto and "Prova" not in texto and botoes["⬅️ Voltar para a lista"] == "bu:5:prefeitura niteroi"
    assert "Nenhum concurso aberto com “astronauta”" in conversar("Astronauta <b>")[0]


def test_numero_digitado_so_e_salario_na_tela_do_salario():
    pessoa(ANA, salario=1000)
    assert "com “5000”" in conversar("/salario", menu.BUSCAR_BT, "5000")[-1]
    assert usuarios.obter(ANA).salario_minimo == 1000


def test_compartilhar_leva_o_amigo_direto_para_a_vaga():
    pessoa(ANA)
    oportunidades.salvar_coleta("pci:sudeste", [vaga("x & y", fim=30)])
    analisar_tudo()
    conversar(f"clique:vg:{ids(ANA)['x & y']}:li:0")
    link = urlparse(conversar.telas[0][2]["📤 Compartilhar"])
    dados = parse_qs(link.query)
    assert (link.netloc, link.path) == ("t.me", "/share/url") and "+" not in link.query
    assert "Órgão x & y · até R$ 5.000 · RJ · inscrições até" in dados["text"][0]
    convite = urlparse(dados["url"][0])
    assert convite.path == "/teste_bot"
    comando = f"/start {parse_qs(convite.query)['start'][0]}"

    respostas = conversar(comando, chat=BETO)  # amigo que nunca usou
    assert len(respostas) == 2 and "VAGA ABERTA" in respostas[0] and "Passo 1 de 4" in respostas[1]
    respostas = conversar(comando)             # quem já usa vê só a vaga
    assert len(respostas) == 1 and "VAGA ABERTA" in respostas[0]
    oportunidades.salvar_coleta("pci:sudeste", [])
    assert "já encerraram" in conversar(comando)[0]
    assert "SEUS FILTROS" in conversar("/start v99999999999999")[0]


def test_nao_me_interessa_na_lista_e_no_alerta():
    ana = pessoa(ANA)
    oportunidades.salvar_coleta("pci:sudeste", [vaga("x", fim=2), vaga("y", fim=3)])
    analisar_tudo()
    x, y = ids(ANA)["x"], ids(ANA)["y"]
    conversar(f"clique:vg:{x}:li:0")
    conversar(f"clique:{conversar.telas[0][2]['👎 Não me interessa']}")
    _, texto, botoes = conversar.telas[-1]
    assert "1 vaga aberta" in texto and "Órgão x" not in texto and botoes["↩️ Desfazer 👎 Órgão x"] == f"des:{x}:li:0"

    conversar(f"clique:nao:{y}")  # num alerta, sem lista para voltar
    _, texto, botoes = conversar.telas[-1]
    assert "Órgão y" in texto and "não aparece mais" in texto and botoes == {"↩️ Desfazer": f"des:{y}"}
    assert "👎" in conversar("rj")[0]  # a busca ainda acha, marcada
    conversar(f"clique:des:{y}")
    assert "VAGA ABERTA" in conversar.telas[-1][1] and "👎 Não me interessa" in conversar.telas[-1][2]
    assert [v.id for v in oportunidades.listar(ana.id).vagas] == [y]


def test_escolher_como_receber_os_alertas():
    pessoa(ANA)
    conversar("/alertas", "clique:ir:alertas")
    assert conversar.telas[0][2]["✅ Na hora em que saem"] == "alertas:1"
    assert "um resumo por dia, às 9h" in conversar("clique:alertas:dia")[-1]
    ana = usuarios.obter(ANA)
    assert ana.recebe_alertas and ana.resumo_diario
    assert "pausados" in conversar("clique:alertas:0")[-1]
    assert "resumo por dia" in conversar("/pausar")[-1]  # retomar mantém o jeito escolhido
    assert "na hora" in conversar("clique:alertas:1")[-1] and not usuarios.obter(ANA).resumo_diario


@pytest.mark.parametrize("acao", ["uf:XX", "uf:todas", "ar:hacker", "es:phd", "sal:abc", "nada", "abrir_menu_principal",
                                  "fav:x:1", "vg:1:li:x", "vg:99999999999999999999:li:0", "li:-5", "ir:admin", "alertas:9",
                                  "nao:1:zz:0", "des:x", "bu:0:DROP;", "sv:0:x", "nao:99999999999"])
def test_clique_desconhecido_nao_muda_nada(acao):
    antes = pessoa(ANA)
    conversar(f"clique:{acao}")
    assert usuarios.obter(ANA) == antes


def test_banco_fora_do_ar_avisa(monkeypatch):
    def quebrado(_):
        raise RuntimeError("sem banco")
    monkeypatch.setattr(usuarios, "obter", quebrado)
    assert "Algo deu errado" in conversar("/perfil")[0]


# --- Fluidez ---
def ao_vivo(*eventos, api=None):
    """Entrega tudo de uma vez ao bot ligado. Devolve [(segundos, chat, método, dados)] e o tempo total."""
    api, linha = api or TelegramFalso(), []
    sessao._memoria.clear()
    original = api.do_request

    async def anotar(url, method, request_data=None, **resto):
        antes, resposta = len(api.respostas), await original(url, method, request_data, **resto)
        for metodo, dados in api.respostas[antes:]:
            linha.append((time.monotonic() - inicio, dados.get("chat_id"), metodo, dados))
        return resposta
    api.do_request = anotar

    async def cena():
        nonlocal inicio
        async with aplicacao(api) as app:
            app.job_queue.scheduler.remove_all_jobs()
            await app.start()
            inicio = time.monotonic()
            for i, (chat, passo) in enumerate(eventos):
                await app.update_queue.put(Update.de_json(evento(i, passo, chat), app.bot))
            await asyncio.sleep(0.05)
            await app.stop()  # como num deploy: termina o que está no meio, inclusive as gravações
    inicio = 0
    asyncio.run(cena())
    return linha


def lento(monkeypatch, nome, segundos):
    original, chamadas = getattr(usuarios, nome), []

    def demorado(*args):
        chamadas.append(args)
        time.sleep(segundos)
        return original(*args)
    monkeypatch.setattr(usuarios, nome, demorado)
    return chamadas


def test_botao_muda_antes_de_o_banco_responder_e_nada_se_perde(monkeypatch):
    pessoa(ANA)
    gravacoes = lento(monkeypatch, "gravar", 0.5)
    linha = ao_vivo(*[(ANA, f"clique:uf:{uf}") for uf in ("SP", "MG", "ES", "SP", "AC", "BA")])
    assert len(linha) == 6 and linha[-1][0] < 0.4  # as seis telas saíram antes da primeira gravação terminar
    assert "✅ BA" in str(linha[-1][3]) and "✅ SP" not in str(linha[-1][3])
    assert usuarios.obter(ANA).estados == ("RJ", "MG", "ES", "AC", "BA")
    assert len(gravacoes) <= 2  # seis toques, no máximo duas idas ao banco


def test_uma_pessoa_nao_espera_a_outra(monkeypatch):
    pessoa(ANA), pessoa(BETO)
    original = oportunidades.listar
    monkeypatch.setattr(oportunidades, "listar", lambda *a: time.sleep(0.5) or original(*a))
    linha = ao_vivo((ANA, "/vagas"), (ANA, "clique:uf:SP"), (BETO, "clique:uf:SP"))
    ordem = [(chat, metodo) for _, chat, metodo, _ in linha]
    assert ordem == [(BETO, "editMessageReplyMarkup"), (ANA, "sendMessage"), (ANA, "editMessageReplyMarkup")]
    assert linha[0][0] < 0.4


def test_se_a_gravacao_falha_avisa_e_volta_ao_que_esta_no_banco(monkeypatch):
    pessoa(ANA)

    def quebrado(_):
        raise RuntimeError("sem banco")
    monkeypatch.setattr(usuarios, "gravar", quebrado)
    linha = ao_vivo((ANA, "clique:uf:SP"))
    assert "Algo deu errado" in linha[-1][3]["text"]
    assert asyncio.run(sessao.obter(ANA)).estados == ("RJ",)


def test_toque_repetido_e_toque_antigo_nao_viram_erro():
    pessoa(ANA)
    recusar = {"editMessageReplyMarkup": ["Bad Request: message is not modified"],
               "answerCallbackQuery": ["Bad Request: query is too old and response timeout expired"]}
    assert conversar("clique:uf:SP", recusar=recusar) == []
    assert usuarios.obter(ANA).estados == ("RJ", "SP")


def test_bot_pede_ao_telegram_mensagens_e_toques_nos_botoes(monkeypatch):
    pedido = {}

    class AppFalsa:
        def run_polling(self, **opcoes):
            pedido.update(opcoes)
    monkeypatch.setattr(main, "keep_alive", lambda: None)
    monkeypatch.setattr(main, "montar_aplicacao", lambda _: AppFalsa())
    main.main()
    assert set(pedido["allowed_updates"]) == {"message", "callback_query"}


class PerfilFalso:
    def __init__(self, descricao="", erro=None):
        self.descricao, self.erro, self.mudancas = descricao, erro, []

    async def set_my_commands(self, comandos):
        if self.erro:
            raise self.erro

    async def get_my_name(self): return BotName("Nome antigo" if not self.descricao else menu.NOME)
    async def set_my_name(self, nome): self.mudancas.append(nome)
    async def get_my_description(self): return BotDescription(self.descricao)
    async def get_my_short_description(self): return BotShortDescription(menu.FRASE_DO_PERFIL)
    async def set_my_description(self, texto): self.mudancas.append(texto)
    async def set_my_short_description(self, texto): self.mudancas.append(texto)


def test_perfil_publica_so_o_que_mudou_e_nao_impede_o_bot_de_ligar():
    assert len(menu.DESCRICAO) <= 512 and len(menu.FRASE_DO_PERFIL) <= 120
    for bot, esperado in ((PerfilFalso(), [menu.NOME, menu.DESCRICAO]), (PerfilFalso(menu.DESCRICAO), []),
                          (PerfilFalso(erro=RetryAfter(30)), [])):
        asyncio.run(main.publicar_perfil(SimpleNamespace(bot=bot)))
        assert bot.mudancas == esperado
