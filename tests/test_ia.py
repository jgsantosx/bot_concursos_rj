import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.genai import errors

from apoio import pessoa, vaga
from src import inteligencia, oportunidades, varredura
from src.inteligencia import CotaExcedida, FalhaIA, analisar_vaga, normalizar_analise
from src.valores import formatar_reais, interpretar_valor


@pytest.mark.parametrize("entrada, esperado", [
    (5000, 5000.0), ("5000", 5000.0), ("5.000", 5000.0), ("5000.50", 5000.5), ("R$ 12.132,37", 12132.37),
    ("1.234.567", 1234567.0), (None, None), ("", None), ("a combinar", None), (-1, None),
    (float("nan"), None), ("inf", None), (True, None),
])
def test_interpretar_valor(entrada, esperado):
    assert interpretar_valor(entrada) == esperado


def test_formatar_reais():
    assert formatar_reais(12132.37) == "R$ 12.132,37"


def test_normaliza_nulos_tipos_errados_e_areas_fora_da_lista():
    dados = normalizar_analise([{
        "salario_valor": None, "areas_atuacao": ["SAUDE", "Tecnologia da Informação", "Astrologia", 7, "saúde"],
        "beneficios": ["VA", "VT"], "banca_organizadora": None, "link_inscricao": "null",
        "fim_inscricao": "31/01/2027", "data_prova": "31/02/2027", "inicio_inscricao": "a definir"}])
    assert dados["areas"] == ["saude", "ti"]
    assert (dados["salario_valor"], dados["beneficios"], dados["banca_organizadora"]) == (0.0, "VA, VT", None)
    assert (dados["fim_inscricao"], dados["data_prova"], dados["inicio_inscricao"]) == ("2027-01-31", None, None)


def test_separa_areas_principais_e_padroniza_a_escolaridade():
    dados = normalizar_analise({"areas_atuacao": ["Militar", "Saúde", "Jurídica", "Educação", "Militar", "Social e Psicologia"],
                                "escolaridade": ["ensino medio", "Superior", "doutorado"]})
    assert (dados["areas"], dados["outras_areas"]) == (["militar", "saude", "juridica"], ["educacao", "social"])
    assert dados["nivel"] == "Médio / Superior"
    assert normalizar_analise({"escolaridade": "não informada"})["nivel"] is None


@pytest.mark.parametrize("link, esperado", [
    ("www.fgv.br", "https://www.fgv.br"), ("http://banca.org.br/x", "http://banca.org.br/x"),
    ("javascript:alert(1)", None), ("site da banca", None), ("http://[", None),
])
def test_link_da_banca(link, esperado):
    assert normalizar_analise({"link_inscricao": link})["link_inscricao"] == esperado


@pytest.fixture
def gemini(monkeypatch):
    """Gemini falso: responde o que o teste mandar e guarda tudo o que recebeu."""
    estado = SimpleNamespace(respostas=[], recebido=[])

    async def generate_content(**pedido):
        estado.recebido.append(str(pedido))
        resposta = estado.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return SimpleNamespace(text=resposta)
    modelos = SimpleNamespace(generate_content=generate_content)
    monkeypatch.setattr(inteligencia, "_cliente", SimpleNamespace(aio=SimpleNamespace(models=modelos)))
    return estado


def test_ia_tenta_de_novo_ate_vir_json_valido(gemini):
    gemini.respostas = ["isto não é json", None, '{"salario_valor": 4500}']
    assert asyncio.run(analisar_vaga("texto"))["salario_valor"] == 4500.0


@pytest.mark.parametrize("link, texto, esperado", [
    ("https://conhecimento.fgv.br/bcb26", "inscrições: site -> https://conhecimento.fgv.br/bcb26", "https://conhecimento.fgv.br/bcb26"),
    ("www.institutoaocp.org.br", "pelo site WWW.INSTITUTOAOCP.ORG.BR .", "https://www.institutoaocp.org.br"),
    ("www.fgv.br", "banca: FGV", None), ("www.fgv.br", "site www.golpe-fgv.br", None), ("null", "x", None)])
def test_link_que_nao_esta_no_texto_e_descartado(gemini, link, texto, esperado):
    gemini.respostas = [f'{{"link_inscricao": "{link}"}}']
    assert asyncio.run(analisar_vaga(texto))["link_inscricao"] == esperado


def test_ia_separa_cota_de_outras_falhas(gemini):
    gemini.respostas = [errors.APIError(429, {"error": {"message": "quota"}})] * 3
    with pytest.raises(CotaExcedida):
        asyncio.run(analisar_vaga("texto"))
    gemini.respostas = [errors.APIError(500, {"error": {"message": "x"}})] * 3
    with pytest.raises(FalhaIA) as falha:
        asyncio.run(analisar_vaga("texto"))
    assert not isinstance(falha.value, CotaExcedida)


# --- A IA não tem acesso a usuários ---
def test_modulo_da_ia_nao_importa_banco_nem_usuarios():
    codigo = ast.parse(Path(inteligencia.__file__).read_text(encoding="utf-8"))
    importados = set()
    for no in ast.walk(codigo):
        if isinstance(no, ast.ImportFrom):
            importados |= {no.module} | {f"{no.module}.{n.name}" for n in no.names}
        elif isinstance(no, ast.Import):
            importados |= {n.name for n in no.names}
    do_projeto = {m for m in importados if m.split(".")[0] in ("src", "config", "main")}
    assert do_projeto == {"src.logger", "src.logger.registrar_log", "src.valores", "src.valores.interpretar_valor",
                          "config.settings", "config.settings.AREAS", "config.settings.AREAS_PRINCIPAIS",
                          "config.settings.ESCOLARIDADES"}
    assert not any(m.split(".")[0] in ("sqlalchemy", "psycopg2", "telegram") for m in importados)


def test_nada_do_usuario_chega_na_ia(gemini, monkeypatch):
    pessoa(987654321, estados=("RJ", "AC"), areas=("saude",), salario=4321, escolaridades=("tecnico",))
    oportunidades.salvar_coleta("pci:sudeste", [vaga("hospital")])
    monkeypatch.setattr(varredura, "extrair_texto_da_pagina", lambda url: "texto público")
    gemini.respostas = ["{}"]
    asyncio.run(varredura.analisar_proxima())
    assert len(gemini.recebido) == 1 and "texto público" in gemini.recebido[0]
    for segredo in ("987654321", "4321", "'AC'", "Acre", "DATABASE_URL", "postgresql"):
        assert segredo not in gemini.recebido[0]
