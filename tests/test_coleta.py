import pytest

from src import scraper
from src.scraper import chave_canonica, estados_do_titulo, extrair_texto_da_pagina, extrair_vagas_pci
from src.scraper_extra import extrair_vagas_extra, ja_publicada


def bloco(titulo, slug, orgao="Órgão", detalhes="8 vagas até R$ 6.155,26", prazo="05/02/2027"):
    return (f'<div class="na"><div class="ca"><a href="/noticias/{slug}" title="{titulo}">{orgao}</a></div>'
            f'<div class="cc">RJ</div><div class="cd">{detalhes}<br/><span>Vários Cargos<br/>'
            f'<span>Médio<br/>Superior</span></span></div><div class="ce"><span>{prazo}</span></div>'
            f'<a href="/apostilas/{slug}">apostila específica</a></div>')


PCI = f"""
<ul><li><a href="https://www.pciconcursos.com.br/concursos/sudeste/#RJ">RJ</a></li></ul>
<div class="ua" id="SP">SÃO PAULO</div>{bloco("Prefeitura - SP abre concurso", "sp", detalhes="Várias vagas", prazo="")}
<div class="ua" id="RJ">RIO DE JANEIRO</div>
{bloco("Câmara de Itaperuna - RJ anuncia concurso", "itaperuna/", "Câmara de Itaperuna")}
{bloco("UERJ abre concurso para Professor Adjunto", "uerj", prazo="Prorrogado de<br/>25/01 a<br/>08/03/2027", detalhes="1.000 vagas")}
<div class="ua" id="NACIONAL">NACIONAL</div>{bloco("Distrito Naval - RJ/MG/ES abre seleção", "naval")}
"""


def test_pci_le_estado_prazo_salario_vagas_cargo_e_nivel():
    sp, itaperuna, uerj, naval = extrair_vagas_pci(PCI)
    assert itaperuna == {
        "chave": "https://pciconcursos.com.br/noticias/itaperuna", "titulo": "Câmara de Itaperuna - RJ anuncia concurso",
        "url": "https://www.pciconcursos.com.br/noticias/itaperuna/", "orgao": "Câmara de Itaperuna", "estados": ["RJ"],
        "areas": [], "fim": "2027-02-05", "salario_maximo": 6155.26, "vagas": 8, "cargo": "Vários Cargos",
        "nivel": "Médio / Superior"}
    assert (uerj["fim"], uerj["vagas"], uerj["salario_maximo"], uerj["areas"]) == ("2027-03-08", 1000, None, ["educacao"])
    assert (sp["estados"], sp["fim"], sp["vagas"]) == (["SP"], None, None)
    assert naval["estados"] == ["BR", "RJ", "MG", "ES"]


@pytest.mark.parametrize("titulo, esperado", [
    ("Marinha do Brasil - AM e RO prorroga", ["AM", "RO"]), ("Prefeitura - RJ abre", []), ("PM / TI abre vagas", []),
])
def test_estados_do_titulo(titulo, esperado):
    assert estados_do_titulo(titulo) == esperado


def test_mesma_vaga_mesma_chave():
    assert chave_canonica("http://www.site.com/a/b/?utm=1#x") == chave_canonica("https://site.com/a/b") == "https://site.com/a/b"


EXTRA = """
<a href="https://concursosnobrasil.com/concursos/">Concursos Abertos em todo o país</a>
<table><tr><th>Órgão</th><th>Vagas</th></tr>
<tr><td><a href="/concursos/2026/12/18/receita/" title="Receita Federal: edital">Receita Federal</a></td><td>146</td></tr>
<tr><td><a href="/concursos/rj/2026/pmerj/" title="Concurso PMERJ: saiu edital"> PMERJ </a></td><td>1.100</td></tr>
<tr><td><a href="/concursos/rj/2026/der/" title="DER RJ autorizado">DER RJ</a> <span>previsto</span></td><td>35</td></tr>
</table>"""


def test_extra_separa_nacional_e_pula_previstos_e_menus():
    receita, pmerj = extrair_vagas_extra(EXTRA)
    assert (receita["estados"], receita["vagas"]) == (["BR"], 146)
    assert (pmerj["titulo"], pmerj["estados"], pmerj["vagas"]) == ("Concurso PMERJ: saiu edital", ["RJ"], 1100)


@pytest.mark.parametrize("orgao, vagas, repetida", [
    ("UERJ", 3, True), ("Câmara de Itaperuna", None, True), ("PMERJ", 100, True), ("Prefeitura de Cordeiro", 8, False),
    ("IFFLU", 131, True), ("Prefeitura de Cordeiro", 109, False), ("Prefeitura de Cordeiro", None, False),
])
def test_reconhece_concurso_que_ja_veio_do_pci(orgao, vagas, repetida):
    abertas = [("UERJ - Universidade do Estado do Rio de Janeiro", 1), ("Camara de Itaperuna", 8), ("SEPM - Polícia", 100),
               ("IFFluminense - Instituto Federal", 91), ("IFFluminense - Instituto Federal", 40), ("Outra", None)]
    assert ja_publicada({"orgao": orgao, "vagas": vagas}, abertas) is repetida


@pytest.mark.parametrize("extrair", [extrair_vagas_pci, extrair_vagas_extra])
def test_mudanca_no_site_vira_erro_em_vez_de_lista_vazia(extrair):
    with pytest.raises(RuntimeError):
        extrair("<html><body>página nova</body></html>")


def test_pagina_junta_pdf_direto_e_ignora_link_javascript(monkeypatch):
    class Resposta:
        content = b"""<nav>menu</nav><p>Texto da vaga</p>
            <a href="javascript:void(0);">EDITAL</a><a href="/arquivos/edital.PDF?v=1">Edital</a>"""
    monkeypatch.setattr(scraper, "baixar", lambda url: Resposta())
    lidos = []
    monkeypatch.setattr(scraper, "ler_pdf_na_memoria", lambda url: lidos.append(url) or "texto do pdf")
    texto = extrair_texto_da_pagina("https://site.com/vaga")
    assert lidos == ["https://site.com/arquivos/edital.PDF?v=1"]
    assert "Texto da vaga" in texto and "texto do pdf" in texto and "menu" not in texto


def test_links_para_fora_vao_para_a_ia_sem_redes_sociais(monkeypatch):
    class Resposta:
        content = """<nav><a href="https://menu.com">menu</a></nav><p>Inscrições no
            <a href="https://conhecimento.fgv.br/concursos/bcb26">site</a> ou no <a href="https://conhecimento.fgv.br/concursos/bcb26">portal</a></p>
            <a href="https://news.google.com/x">Seguir no Google</a><a href="https://t.me/canal">Canal</a>
            <a href="/outra">Outra notícia</a><a href="https://anuncio.com"><img></a><a href="javascript:void(0);">Banca</a>
            <a href="https://xt.me.org.br/x">Edital</a>""".encode()
    monkeypatch.setattr(scraper, "baixar", lambda url: Resposta())
    texto = extrair_texto_da_pagina("https://www.site.com/vaga")
    assert texto.endswith("--- LINKS DA PÁGINA --- site -> https://conhecimento.fgv.br/concursos/bcb26 Edital -> https://xt.me.org.br/x")
