import re
import unicodedata
from collections import Counter
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config.settings import ESTADOS
from src.scraper import baixar, montar_item

URL_EXTRA = "https://concursosnobrasil.com/concursos/"


def extrair_vagas_extra(html):
    """
    Lê a tabela de concursos da página. As linhas marcadas como "previsto" ficam de
    fora: ainda não têm edital nem inscrição.
    """
    tabela = BeautifulSoup(html, 'html.parser').find('table')
    if tabela is None:
        raise RuntimeError("tabela não encontrada no Concursos no Brasil (o site mudou?)")

    vagas = []
    for linha in tabela.find_all('tr'):
        link = linha.select_one('td a[href]')
        if link is None:
            continue
        orgao = link.get_text(' ', strip=True)
        celulas = linha.find_all('td')
        if 'previsto' in celulas[0].get_text(' ', strip=True).replace(orgao, '', 1).lower():
            continue
        url = urljoin(URL_EXTRA, link['href'])
        # /concursos/rj/2026/... é do estado; /concursos/2026/... é nacional
        sigla = re.search(r"/concursos/([a-z]{2})/", url)
        uf = sigla.group(1).upper() if sigla and sigla.group(1).upper() in ESTADOS else 'BR'
        numero = re.sub(r"\D", "", celulas[1].get_text()) if len(celulas) > 1 else ""
        vagas.append(montar_item(
            titulo=(link.get('title') or orgao).strip(), url=url, orgao=orgao, estados=[uf],
            vagas=int(numero) if numero else None))
    return vagas


def buscar_vagas_extra(uf):
    return extrair_vagas_extra(baixar(f"{URL_EXTRA}{uf.lower()}/").content)


def _nomes(orgao):
    """'UERJ - Universidade do Estado' -> {'uerj', 'universidade do estado'}"""
    texto = unicodedata.normalize("NFKD", orgao or "").encode("ascii", "ignore").decode().lower()
    return {p.strip() for p in re.split(r"\s[-–]\s|[()]", texto) if len(p.strip()) > 2}


def ja_publicada(vaga, abertas):
    """
    O mesmo concurso já veio do PCI? Compara o órgão ou, quando o nome muda entre os
    sites (PMERJ e SEPM), um número de vagas alto o bastante para não ser coincidência.
    O número também pode ser a soma: o PCI separa os editais que o outro site junta.
    """
    nomes = _nomes(vaga["orgao"])
    if any(nomes & _nomes(orgao) for orgao, _ in abertas):
        return True
    somas = Counter()
    for orgao, vagas in abertas:
        somas[orgao] += vagas or 0
    return (vaga["vagas"] or 0) >= 20 and vaga["vagas"] in {*somas.values(), *(vagas for _, vagas in abertas)}
