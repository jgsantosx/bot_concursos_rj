import asyncio
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from telegram.error import BadRequest, Forbidden, TimedOut

from apoio import BotFalso, analisar_tudo, analise, mudar, pessoa, vaga
from src import banco, oportunidades, usuarios, varredura
from src.inteligencia import CotaExcedida, FalhaIA

A, B = 101, 102
PCI = "pci:sudeste"


def coletar(*itens, origem=PCI):
    return oportunidades.salvar_coleta(origem, list(itens))


def novidade(*itens):
    """Uma leitura vazia antes: o que vem depois conta como concurso novo."""
    coletar()
    return coletar(*itens)


def distribuir(bot=None):
    bot = bot or BotFalso()
    asyncio.run(varredura.distribuir(bot))
    return bot


def lista(chat, inicio=0):
    """(órgãos da página, total, em análise)"""
    pagina = oportunidades.listar(usuarios.obter(chat).id, inicio)
    return [v.orgao.removeprefix("Órgão ") for v in pagina.vagas], pagina.total, pagina.em_analise


VAZIA = ([], 0, 0)


# --- Inscrição encerrada não aparece ---
def test_prazo_vencido_na_lista_nem_e_analisado():
    pessoa(A)
    novidade(vaga("ontem", fim=-1), vaga("hoje", fim=0), vaga("sem-prazo", fim=None))
    assert sorted(analisar_tudo()) == ["Concurso hoje", "Concurso sem-prazo"]
    bot = distribuir()
    assert len(bot.para(A)) == 2 and not any("ontem" in t for t in bot.para(A))
    assert any("último dia!" in t for t in bot.para(A))


def test_prazo_que_vence_na_fila_nao_e_enviado(monkeypatch):
    pessoa(A)
    novidade(vaga("curta", fim=1))
    analisar_tudo()
    amanha_passou = banco.hoje() + varredura.timedelta(days=2)
    monkeypatch.setattr(oportunidades, "hoje", lambda: amanha_passou)
    assert distribuir().enviadas == [] and lista(A) == VAZIA
    assert oportunidades.encerrar_vencidas() == 1


def test_prazo_vencido_que_so_a_ia_descobriu():
    pessoa(A)
    novidade(vaga("velha", fim=None))
    analisar_tudo(fim_inscricao="09/09/2025")
    assert distribuir().enviadas == [] and lista(A) == VAZIA


def test_concurso_que_saiu_da_lista_e_encerrado_e_prorrogado_volta():
    pessoa(A)
    novidade(vaga("some", fim=None), vaga("fica"))
    analisar_tudo()
    coletar(vaga("fica"))
    assert [t.count("Concurso fica") for t in distribuir().para(A)] == [1]
    coletar(vaga("fica"), vaga("some", fim=10))
    assert "Concurso some" in distribuir().para(A)[0]


def test_prazo_da_lista_vale_mais_que_o_da_ia():
    pessoa(A)
    novidade(vaga("x", fim=10))
    analisar_tudo(fim_inscricao="01/01/2020")
    assert "faltam 10 dias" in distribuir().para(A)[0]


# --- Quem recebe o quê ---
def test_cada_um_recebe_so_o_que_combina_e_uma_vez():
    pessoa(A, estados=("RJ",), areas=("saude",), salario=3000)
    pessoa(B, estados=("SP", "BR"), areas=("ti",))
    novidade(vaga("rj-boa"), vaga("rj-baixo", salario=1500), vaga("rj-sem-salario", salario=None),
             vaga("sp", uf="SP"), vaga("nacional", uf="BR"), vaga("mg", uf="MG"))
    analisar_tudo(areas_atuacao=["Saúde"])
    bot = distribuir()
    assert len(bot.para(A)) == 2 and all("rj-boa" in t or "rj-sem-salario" in t for t in bot.para(A))
    assert bot.para(B) == []
    assert distribuir(bot) and len(bot.enviadas) == 2


def test_nao_gasta_ia_com_vaga_que_ninguem_quer():
    pessoa(A, areas=("ti",), salario=4000)
    coletar(vaga("prof", titulo="UERJ abre vaga para Professor"), vaga("baixo", salario=2000), vaga("mg", uf="MG"), vaga("ok"))
    assert analisar_tudo() == ["Concurso ok"]


def test_primeira_leitura_e_estoque_e_so_aparece_na_lista():
    pessoa(A)
    coletar(*(vaga(f"v{i}", fim=i + 1) for i in range(7)))
    assert lista(A) == ([], 0, 7)
    analisar_tudo()
    assert distribuir().enviadas == []
    assert lista(A) == (["v0", "v1", "v2", "v3", "v4"], 7, 0)
    assert lista(A, 5) == (["v5", "v6"], 7, 0)
    assert lista(A, 50) == lista(A)  # a lista encolheu: volta para o começo


def test_trocar_filtro_nao_despeja_vagas_antigas():
    pessoa(A, estados=("RJ",))
    pessoa(B, estados=("SP",))
    novidade(vaga("sp", uf="SP"))
    analisar_tudo()
    mudar(A, estados=("RJ", "SP"))
    assert distribuir().para(A) == [] and lista(A)[0] == ["sp"]


def test_pausado_nao_recebe_mas_ve_a_lista():
    pessoa(A)
    novidade(vaga("x"))
    analisar_tudo()
    mudar(A, recebe_alertas=False)
    assert distribuir().enviadas == [] and lista(A)[0] == ["x"]


def test_area_secundaria_nao_gera_alerta_e_fica_no_fim_da_lista():
    pessoa(A, areas=("ti",))
    pessoa(B, areas=("militar",))
    novidade(vaga("marinha", fim=5))
    analisar_tudo(areas_atuacao=["Militar", "Saúde", "Jurídica", "Tecnologia da Informação"])
    coletar(vaga("marinha", fim=5), vaga("so-ti", fim=20))
    analisar_tudo(areas_atuacao=["Tecnologia da Informação"])
    bot = distribuir()
    assert ["so-ti" in t for t in bot.para(A)] == [True] and ["marinha" in t for t in bot.para(B)] == [True]
    assert "e outras" in bot.para(B)[0]
    assert lista(A)[0] == ["so-ti", "marinha"] and lista(B)[0] == ["marinha"]
    pagina = oportunidades.listar(usuarios.obter(A).id)
    assert [v.principal for v in pagina.vagas] == [True, False]


@pytest.mark.parametrize("escolhidas, esperadas", [
    ((), {"sup", "medio", "fund", "tec", "nada"}), (("medio",), {"medio", "fund", "nada"}),
    (("superior",), {"sup", "nada"}), (("tecnico", "fundamental"), {"tec", "fund", "nada"})])
def test_filtro_de_escolaridade(escolhidas, esperadas):
    pessoa(A, escolaridades=escolhidas)
    coletar(vaga("sup", nivel="Superior"), vaga("medio", nivel="Ensino Médio"), vaga("fund", nivel="Alfabetizado / Médio"),
            vaga("tec", nivel="Ensino Técnico"), vaga("nada", nivel=None))
    analisar_tudo()
    assert set(lista(A)[0]) == esperadas


def test_escolaridade_que_so_a_ia_achou_sobrevive_a_nova_coleta():
    pessoa(A, escolaridades=("medio",))
    coletar(vaga("x"))
    analisar_tudo(escolaridade=["Superior"])
    coletar(vaga("x"))
    assert lista(A) == VAZIA


# --- Entrega ---
def test_quem_bloqueou_e_desativado_sem_atrapalhar_os_outros():
    pessoa(A), pessoa(B)
    novidade(vaga("x"), vaga("y"))
    analisar_tudo()
    bot = distribuir(BotFalso({A: [Forbidden("bloqueado")]}))
    assert bot.para(A) == [] and len(bot.para(B)) == 2
    assert distribuir(bot).para(A) == []
    usuarios.registrar(A, A)  # voltou e mandou /start
    assert len(distribuir(bot).para(A)) == 2


def test_falha_de_envio_tenta_de_novo_e_desiste_no_limite():
    pessoa(A)
    novidade(vaga("x"))
    analisar_tudo()
    distribuir(BotFalso({A: [TimedOut()] * 3}))
    assert len(distribuir().para(A)) == 1

    novidade(vaga("y"))
    analisar_tudo()
    for _ in range(oportunidades.MAX_TENTATIVAS_ENTREGA):
        assert distribuir(BotFalso({A: [TimedOut()] * 3})).enviadas == []
    assert distribuir().enviadas == []


def test_dois_envios_ao_mesmo_tempo_so_um_vale():
    usuario = pessoa(A)
    novidade(vaga("x"))
    analisar_tudo()
    alvo = oportunidades.listar(usuario.id).vagas[0].id
    with ThreadPoolExecutor(8) as p:
        assert sum(p.map(lambda _: oportunidades.reservar_entrega(usuario.id, alvo), range(16))) == 1


def test_formato_recusado_reenvia_em_texto_puro_e_mensagem_longa_cabe():
    pessoa(A)
    novidade(vaga("x"))
    analisar_tudo(resumo="salário < 5 mil & VA " + "<" * 9000, beneficios="&" * 9000, link_inscricao="www.banca.com.br")
    bot = distribuir(BotFalso({A: [BadRequest("can't parse entities")]}))
    mensagem = bot.enviadas[0]
    assert "parse_mode" not in mensagem and "<b>" not in mensagem["text"] and "salário < 5 mil & VA" in mensagem["text"]
    assert len(mensagem["text"]) < 4096
    links, salvar, _ = mensagem["reply_markup"].inline_keyboard
    assert links[0].url.startswith("https://www.google.com/search?q=inscri%C3%A7%C3%A3o") and links[1].url == "https://site.com/x"
    assert salvar[0].callback_data.startswith("fav:")


# --- Coleta e IA ---
@pytest.fixture
def fontes(monkeypatch):
    lidas = []
    monkeypatch.setattr(varredura, "buscar_vagas", lambda r: lidas.append(r) or [vaga(f"pci-{r}", vagas=100)])
    monkeypatch.setattr(varredura, "buscar_vagas_extra", lambda uf: lidas.append(uf) or [
        vaga("repetida", uf=uf, vagas=100), vaga(f"so-{uf}", uf=uf, vagas=3), vaga("de-outro", uf="BR")])
    monkeypatch.setattr(varredura, "extrair_texto_da_pagina", lambda url: "texto")
    return lidas


def test_coleta_so_o_que_alguem_acompanha_e_nao_repete_em_seguida(fontes):
    asyncio.run(varredura.coletar())
    assert fontes == []
    pessoa(A, estados=("RJ",))
    asyncio.run(varredura.coletar())
    asyncio.run(varredura.coletar())
    assert fontes == ["sudeste", "RJ"]
    with banco.transacao() as conn:
        titulos = set(conn.execute(text("SELECT titulo FROM oportunidades")).scalars())
    assert titulos == {"Concurso pci-sudeste", "Concurso so-RJ"}


def test_fonte_fora_do_ar_nao_derruba_as_outras_nem_apaga_vagas(fontes, monkeypatch):
    pessoa(A)
    coletar(vaga("antiga"))
    with banco.transacao() as conn:
        conn.execute(text("UPDATE coletas SET ultima = ultima - interval '5 hours'"))

    def quebrada(_):
        raise RuntimeError("fora do ar")
    monkeypatch.setattr(varredura, "buscar_vagas", quebrada)
    asyncio.run(varredura.coletar())
    assert varredura.fontes_com_erro == {PCI: "fora do ar"} and fontes == ["RJ"]
    assert "Concurso antiga" in analisar_tudo()


def ia(monkeypatch, resposta):
    async def analisar(_):
        if isinstance(resposta, Exception):
            raise resposta
        return resposta
    monkeypatch.setattr(varredura, "analisar_vaga", analisar)


def test_ciclo_completo_analisa_e_entrega(fontes, monkeypatch):
    pessoa(A)
    novidade(vaga("x"))
    ia(monkeypatch, analise(salario_valor=7000, areas_atuacao=["Tecnologia da Informação"]))
    bot = BotFalso()
    asyncio.run(varredura.processar(bot))
    assert "Tecnologia da Informação" in bot.para(A)[0] and "R$ 7.000,00" in bot.para(A)[0]


def test_falha_da_ia_adia_e_depois_segue_sem_analise(fontes, monkeypatch):
    pessoa(A)
    novidade(vaga("x"))
    ia(monkeypatch, FalhaIA("erro"))
    bot = BotFalso()
    for _ in range(3):
        asyncio.run(varredura.processar(bot))
        asyncio.run(varredura.processar(bot))  # em seguida não insiste: espera o horário marcado
        with banco.transacao() as conn:
            conn.execute(text("UPDATE oportunidades SET analisar_apos = NULL"))
    alerta, aviso = bot.para(A)
    assert "Concurso x" in alerta and "manualmente" in alerta and "Terminei de ler" in aviso


def test_cota_da_ia_e_teto_diario_param_a_fila(fontes, monkeypatch):
    pessoa(A)
    coletar(vaga("x"), vaga("y"))
    ia(monkeypatch, analise())
    monkeypatch.setattr(varredura, "ANALISES_POR_DIA", 1)
    for _ in range(3):
        asyncio.run(varredura.analisar_proxima())
    assert oportunidades.analises_hoje() == 1

    monkeypatch.setattr(varredura, "ANALISES_POR_DIA", 100)
    ia(monkeypatch, CotaExcedida("429"))
    asyncio.run(varredura.analisar_proxima())
    assert varredura.ia_em_descanso()
    ia(monkeypatch, analise())
    asyncio.run(varredura.analisar_proxima())
    assert oportunidades.analises_hoje() == 1


def test_outra_copia_do_bot_segura_a_trava(fontes):
    pessoa(A)
    assert banco.pegar_trava("coleta", "outra-copia")
    asyncio.run(varredura.coletar())
    assert fontes == []


def test_trava_e_solta_ao_terminar_mesmo_com_erro(fontes, monkeypatch):
    """Bot religado (deploy) começa a trabalhar na hora, sem esperar a trava da cópia antiga vencer."""
    pessoa(A)
    asyncio.run(varredura.coletar())
    asyncio.run(varredura.processar(BotFalso()))

    async def quebrar():
        raise RuntimeError("erro")
    monkeypatch.setattr(varredura, "analisar_proxima", quebrar)
    with pytest.raises(RuntimeError):
        asyncio.run(varredura.processar(BotFalso()))
    assert banco.pegar_trava("coleta", "bot-religado") and banco.pegar_trava("processamento", "bot-religado")


def test_quem_chega_recebe_uma_lista_e_o_aviso_de_fim(fontes, monkeypatch):
    pessoa(A), pessoa(B, areas=("ti",))
    coletar(*(vaga(f"v{i}", fim=i + 1) for i in range(7)))
    ia(monkeypatch, analise(areas_atuacao=["Saúde"]))
    bot = BotFalso()
    for _ in range(4):
        asyncio.run(varredura.processar(bot))
    assert bot.enviadas == []
    asyncio.run(varredura.processar(bot))  # a quinta vaga enche a página
    assert len(bot.enviadas) == 1 and "5 vagas abertas" in bot.para(A)[0] and "Lendo mais 2" in bot.para(A)[0]
    for _ in range(4):
        asyncio.run(varredura.processar(bot))
    ana, beto = bot.para(A), bot.para(B)
    assert len(ana) == 2 and "Terminei de ler" in ana[1] and "7 abertos combinam" in ana[1]
    assert len(beto) == 1 and "Nenhum combina" in beto[0]


def test_quem_chega_nao_espera_a_pagina_encher(fontes, monkeypatch):
    pessoa(A)
    coletar(vaga("a"), vaga("b"), vaga("c"))
    ia(monkeypatch, analise())
    bot = BotFalso()
    asyncio.run(varredura.processar(bot))
    assert bot.enviadas == []
    with banco.transacao() as conn:
        conn.execute(text("UPDATE preferencias_usuario SET filtros_desde = filtros_desde - interval '4 minutes'"))
    asyncio.run(varredura.dar_boas_vindas(bot))
    asyncio.run(varredura.dar_boas_vindas(bot))
    assert len(bot.enviadas) == 1 and "1 vaga aberta" in bot.para(A)[0]


def test_quem_ja_usava_a_versao_anterior_nao_recebe_boas_vindas_de_novo():
    usuario = pessoa(A)
    coletar(vaga("x"))
    analisar_tudo()
    usuarios.marcar_primeira_leitura(usuario.id)
    bot = BotFalso()
    asyncio.run(varredura.dar_boas_vindas(bot))
    assert bot.enviadas == []


# --- Vagas salvas e lembretes ---
@pytest.fixture
def relogio(monkeypatch):
    """Muda o dia e a hora que o bot enxerga."""
    def acertar(dias=0, hora=10):
        momento = (banco_agora() + varredura.timedelta(days=dias)).replace(hour=hora)
        monkeypatch.setattr(banco, "agora", lambda: momento)
    banco_agora = banco.agora
    acertar()
    return acertar


def lembrar(bot=None):
    bot = bot or BotFalso()
    asyncio.run(varredura.avisar_do_dia(bot))
    return bot


def salvar(chat, nome):
    usuario = usuarios.obter(chat)
    alvo = next(v for v in oportunidades.listar(usuario.id).vagas if nome in v.titulo)
    return oportunidades.salvar_vaga(usuario.id, alvo.id)


def test_lembrete_sai_3_dias_antes_uma_vez_e_so_de_dia(relogio):
    pessoa(A), pessoa(B)
    coletar(vaga("x", fim=10), vaga("y", fim=10), vaga("sem-prazo", fim=None))
    analisar_tudo()
    salvar(A, "x"), salvar(A, "sem-prazo")
    mudar(A, recebe_alertas=False, estados=("SP",))  # pausar ou trocar filtro não cancela o lembrete
    relogio(dias=6)
    assert lembrar().enviadas == []
    relogio(dias=7, hora=3)
    assert lembrar().enviadas == []
    relogio(dias=7, hora=9)
    bot = lembrar()
    assert len(bot.enviadas) == 1 and "FALTAM 3 DIAS" in bot.para(A)[0] and "Concurso x" in bot.para(A)[0]
    assert "Salva" in bot.enviadas[0]["reply_markup"].inline_keyboard[1][0].text
    relogio(dias=8)
    assert lembrar().enviadas == []


def test_prorrogou_lembra_de_novo_e_encerrada_nao_lembra(relogio):
    pessoa(A)
    coletar(vaga("x", fim=3), vaga("some", fim=3))
    analisar_tudo()
    salvar(A, "x"), salvar(A, "some")
    assert lembrar().enviadas == []  # acabou de salvar e viu o prazo
    coletar(vaga("x", fim=3))        # "some" saiu do site
    relogio(dias=1)
    assert len(lembrar().enviadas) == 1
    coletar(vaga("x", fim=20))
    assert lembrar().enviadas == []
    relogio(dias=18)
    assert len(lembrar().enviadas) == 1
    relogio(dias=22)
    assert lembrar().enviadas == [] and oportunidades.listar_salvas(usuarios.obter(A).id).total == 0


def test_lembrete_que_falhou_tenta_de_novo_e_bloqueio_desativa(relogio):
    pessoa(A)
    coletar(vaga("x", fim=3))
    analisar_tudo()
    salvar(A, "x")
    relogio(dias=1)
    assert lembrar(BotFalso({A: [TimedOut()] * 3})).enviadas == []
    assert lembrar(BotFalso({A: [Forbidden("bloqueado")]})).enviadas == [] and lembrar().enviadas == []
    usuarios.registrar(A, A)
    assert len(lembrar().enviadas) == 1


# --- Resumo diário ---
def test_resumo_sai_uma_vez_por_dia_no_lugar_dos_alertas(relogio):
    ana = pessoa(A)
    mudar(A, resumo_diario=True)
    pessoa(B)
    relogio(hora=8)
    novidade(vaga("x", fim=9), vaga("y", fim=5))
    analisar_tudo()
    bot = distribuir()
    assert bot.para(A) == [] and len(bot.para(B)) == 2  # quem quer na hora recebe na hora
    assert lembrar().enviadas == []
    relogio(hora=9)
    bot = lembrar()
    assert len(bot.enviadas) == 1 and "2 concursos novos" in bot.para(A)[0]
    assert bot.para(A)[0].index("Órgão y") < bot.para(A)[0].index("Órgão x")

    coletar(vaga("x", fim=9), vaga("y", fim=5), vaga("z", fim=9))
    analisar_tudo()
    assert lembrar().enviadas == [] and distribuir().para(A) == []  # só amanhã
    relogio(dias=1, hora=9)
    bot = lembrar()
    assert len(bot.enviadas) == 1 and "1 concurso novo" in bot.para(A)[0] and "Órgão z" in bot.para(A)[0]
    relogio(dias=2, hora=9)
    assert lembrar().enviadas == []  # dia sem novidade não tem mensagem
    mudar(A, resumo_diario=False)
    assert distribuir().para(A) == [] and usuarios.obter(A).id == ana.id


def test_resumo_com_muita_coisa_e_com_falha_de_envio(relogio):
    pessoa(A)
    mudar(A, resumo_diario=True)
    novidade(*(vaga(f"v{i:02}", titulo="<b> & " * 60, fim=i + 1) for i in range(12)))
    analisar_tudo(cargo_principal="Cargo & muito comprido " * 10)
    assert lembrar(BotFalso({A: [TimedOut()] * 3})).enviadas == []
    bot = lembrar()
    texto, teclado = bot.para(A)[0], bot.enviadas[0]["reply_markup"].inline_keyboard
    assert "12 concursos novos" in texto and "mais 2 na lista" in texto and len(texto) < 4096
    assert [len(l) for l in teclado] == [5, 5, 1]
    assert lembrar(BotFalso()).enviadas == []


# --- Sem interesse ---
def test_descartada_some_so_para_quem_descartou_e_volta_ao_desfazer(relogio):
    ana, _ = pessoa(A), pessoa(B)
    novidade(vaga("x", fim=3), vaga("y", fim=3))
    analisar_tudo()
    salvar(A, "x")
    alvo = next(v.id for v in oportunidades.listar(ana.id).vagas if v.orgao == "Órgão x")
    assert oportunidades.descartar(ana.id, alvo) == "Órgão x" and oportunidades.descartar(ana.id, 999999) is None
    assert lista(A)[0] == ["y"] and lista(B)[0] == ["x", "y"]
    assert oportunidades.listar_salvas(ana.id).total == 0
    bot = distribuir()
    assert len(bot.para(A)) == 1 and len(bot.para(B)) == 2
    relogio(dias=1)
    assert lembrar().enviadas == []
    oportunidades.desfazer_descarte(ana.id, alvo)
    assert lista(A)[0] == ["x", "y"] and oportunidades.listar_salvas(ana.id).total == 1 and len(lembrar().enviadas) == 1


# --- Busca ---
@pytest.mark.parametrize("texto, termo", [
    ("Prefeitura de Niterói!", "prefeitura niteroi"), ("concurso para professor no Pará", "professor pa"),
    ("vaga em São Paulo", "sp"), ("Mato Grosso do Sul", "ms"), ("polícia rio de janeiro", "policia rj"), ("TI ti Ti", "ti"),
    ("%' OR 1=1 --", "or"), (".*", ""), ("a e o", ""), ("x" * 90, ""), ("abc " * 30, "abc")])
def test_termo_de_busca(texto, termo):
    assert oportunidades.termo_de_busca(texto) == termo


def test_todo_termo_cabe_no_botao():
    termo = oportunidades.termo_de_busca(" ".join(f"palavra{i}" for i in range(20)))
    assert len(f"nao:999999999:bu:999999:{termo}") <= 64


def test_busca_ignora_filtros_acentos_e_ordem_mas_nao_o_prazo():
    ana = pessoa(A, estados=("RJ",), areas=("ti",), salario=9000)
    coletar(vaga("n1", uf="SP", titulo="PREFEITURA DE NITERÓI - SP abre", fim=9, cargo="Enfermeiro"),
            vaga("n2", titulo="Câmara de Niterói", fim=5), vaga("n3", titulo="Prefeitura de Niterói", fim=-1),
            vaga("n4", titulo="Instituto Patinho", fim=3))

    def achar(texto):
        return [v.orgao.removeprefix("Órgão ") for v in oportunidades.buscar(ana.id, oportunidades.termo_de_busca(texto)).vagas]
    assert achar("niteroi") == ["n2", "n1"] and achar("niterói prefeitura") == ["n1"]
    assert achar("enferm são paulo") == ["n1"] and achar("rj") == ["n4", "n2"]
    assert achar("ti") == [] and achar("inho") == [] and achar("de") == []


def test_busca_acha_pela_area_cargo_e_banca_que_a_ia_identificou():
    ana = pessoa(A)
    coletar(vaga("x"))
    assert oportunidades.buscar(ana.id, "ti").total == 0
    analisar_tudo(areas_atuacao=["Tecnologia da Informação"], cargo_principal="Analista de Segurança", banca_organizadora="Cebraspe")
    for texto in ("TI", "tecnologia da informação", "informática rj", "segurança", "cebraspe"):
        assert oportunidades.buscar(ana.id, oportunidades.termo_de_busca(texto)).total == 1, texto


def test_vaga_salva_pela_busca_entra_na_fila_da_ia():
    ana = pessoa(A, estados=("SP",))
    coletar(vaga("x"), vaga("y"))
    assert analisar_tudo() == []
    oportunidades.salvar_vaga(ana.id, oportunidades.buscar(ana.id, "rj").vagas[0].id)
    assert analisar_tudo() == ["Concurso x"]


def test_aviso_de_fim_espera_a_coleta(fontes, monkeypatch):
    pessoa(A)
    bot = BotFalso()
    asyncio.run(varredura.processar(bot))
    assert bot.enviadas == []


def test_bot_responde_enquanto_coleta(fontes, monkeypatch):
    pessoa(A)
    monkeypatch.setattr(varredura, "buscar_vagas", lambda r: time.sleep(0.4) or [vaga("x")])

    async def cena():
        tarefa, voltas = asyncio.create_task(varredura.coletar()), 0
        while not tarefa.done():
            await asyncio.sleep(0.01)
            voltas += 1
        return voltas
    assert asyncio.run(cena()) > 15


def test_estrutura_soma_com_a_da_versao_anterior():
    """Banco criado pela outra versão do SaaS: as tabelas ganham colunas e os dados ficam."""
    with banco.transacao() as conn:
        for tabela, colunas in {"preferencias_usuario": ["estados", "filtros_desde", "primeira_leitura_em", "primeira_lista_em",
                                                         "escolaridades"],
                                "oportunidades": ["escolaridades", "outras_areas", "origem", "estados", "areas", "salario_maximo", "vagas", "cargo", "nivel",
                                                  "novidade", "tentativas_analise", "analisar_apos"]}.items():
            for coluna in colunas:
                conn.execute(text(f"ALTER TABLE {tabela} DROP COLUMN {coluna}"))
        conn.execute(text("INSERT INTO oportunidades (canonical_key, titulo, url) VALUES ('https://site.com/x', 'Antiga', 'u')"))
    banco._tabelas_prontas = False
    pessoa(A)
    coletar(vaga("x", fim=5))
    assert analisar_tudo() == ["Concurso x"] and lista(A)[0] == ["x"]
    with banco.transacao() as conn:
        assert conn.execute(text("SELECT count(*) FROM oportunidades")).scalar_one() == 1
