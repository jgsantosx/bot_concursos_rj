import io
import re
from datetime import datetime
from urllib.parse import urljoin, urlparse

import pdfplumber
import requests
from bs4 import BeautifulSoup

from config.settings import ESTADOS
from src.logger import registrar_log
from src.valores import interpretar_valor

URL_PCI = "https://www.pciconcursos.com.br/concursos/"
CABECALHOS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/110.0.0.0 Safari/537.36'
}
MAX_PAGINAS_PDF = 12
MAX_LINKS = 20
# Links que aparecem em toda página e nunca são o site da inscrição
REDES = ("google.com", "whatsapp.com", "t.me", "telegram.me", "facebook.com", "instagram.com", "twitter.com", "x.com",
         "linkedin.com", "youtube.com", "tiktok.com")


def baixar(url):
    """GET com tempo limite. Levanta erro se o site não responder com sucesso."""
    resposta = requests.get(url, headers=CABECALHOS, timeout=20)
    resposta.raise_for_status()
    return resposta


def chave_canonica(url):
    """Mesma vaga, mesma chave: ignora www, http/https, barra final e parâmetros."""
    partes = urlparse(url)
    return f"https://{(partes.hostname or '').removeprefix('www.')}{partes.path.rstrip('/')}"


def areas_pelo_titulo(titulo):
    """
    Pista sem custo: mais de um terço das vagas é de professor. Saber isso antes evita
    gastar IA com elas quando ninguém acompanha Educação.
    """
    titulo = titulo.lower()
    if re.search(r"professor|docente", titulo):
        return ["educacao"]
    if re.search(r"est[áa]gi", titulo):
        return ["estagio"]
    return []


def estados_do_titulo(titulo):
    """'Distrito Naval - RJ/MG/ES abre seleção' -> RJ, MG e ES."""
    achado = re.search(r"\b[A-Z]{2}(?:\s*(?:/|,|\be\b)\s*[A-Z]{2}\b)+", titulo)
    siglas = re.findall(r"[A-Z]{2}", achado.group()) if achado else []
    return siglas if all(s in ESTADOS for s in siglas) else []


def montar_item(titulo, url, orgao, estados, fim=None, salario=None, vagas=None, cargo=None, nivel=None):
    return {
        "chave": chave_canonica(url), "titulo": titulo, "orgao": orgao, "url": url,
        "estados": list(dict.fromkeys([*estados, *estados_do_titulo(titulo)])), "areas": areas_pelo_titulo(titulo),
        "fim": fim, "salario_maximo": salario, "vagas": vagas, "cargo": cargo, "nivel": nivel,
    }


def _ultima_data(texto):
    """'Prorrogado de 25/01 a 08/03/2027' -> 2027-03-08 (o prazo é sempre a última data)."""
    datas = re.findall(r"\d{2}/\d{2}/\d{4}", texto)
    try:
        return datetime.strptime(datas[-1], "%d/%m/%Y").date().isoformat() if datas else None
    except ValueError:
        return None


def _ler_bloco_pci(bloco, uf):
    link = bloco.select_one('.ca > a[href]')
    if link is None:
        return None
    orgao = link.get_text(' ', strip=True)
    detalhes, prazo = bloco.select_one('.cd'), bloco.select_one('.ce')
    texto = detalhes.get_text(' ', strip=True) if detalhes else ''
    vagas = re.search(r"([\d.]+)\s+vagas?", texto)
    salario = re.search(r"R\$\s*([\d.]+(?:,\d+)?)", texto)

    # <span>Cargo<br/><span>Nível</span></span>
    externo = detalhes.find('span') if detalhes else None
    interno = externo.find('span') if externo else None
    nivel = interno.get_text(' / ', strip=True) if interno else None
    if interno:
        interno.extract()
    cargo = externo.get_text(' ', strip=True) if externo else None

    return montar_item(
        titulo=(link.get('title') or orgao).strip(), url=urljoin(URL_PCI, link['href']), orgao=orgao, estados=[uf],
        fim=_ultima_data(prazo.get_text(' ', strip=True)) if prazo else None,
        salario=interpretar_valor(salario.group(1)) if salario else None,
        vagas=int(vagas.group(1).replace('.', '')) if vagas and vagas.group(1).strip('.') else None,
        cargo=cargo or None, nivel=nivel or None)


def extrair_vagas_pci(html):
    """Lê a página de uma região: cabeçalhos de estado (.ua) seguidos dos concursos dele (.na)."""
    vagas, uf = [], None
    for bloco in BeautifulSoup(html, 'html.parser').select('div.ua, div.na'):
        if 'ua' in bloco['class']:
            sigla = bloco.get('id') or ''
            uf = 'BR' if sigla == 'NACIONAL' else sigla if sigla in ESTADOS else None
        elif uf:
            vaga = _ler_bloco_pci(bloco, uf)
            if vaga:
                vagas.append(vaga)
    if not vagas:
        raise RuntimeError("nenhum concurso reconhecido na página do PCI Concursos (o site mudou?)")
    return vagas


def buscar_vagas(regiao):
    return extrair_vagas_pci(baixar(f"{URL_PCI}{regiao}/").content)


def ler_pdf_na_memoria(url_pdf):
    """Baixa o PDF para a memória e extrai o texto das primeiras páginas."""
    try:
        with pdfplumber.open(io.BytesIO(baixar(url_pdf).content)) as pdf:
            paginas = [pagina.extract_text() or "" for pagina in pdf.pages[:MAX_PAGINAS_PDF]]
        return "\n".join(paginas).strip()
    except Exception as e:
        registrar_log(f"Falha ao ler o PDF {url_pdf}: {e}", "AVISO")
        return ""


def _e_do_site(endereco, sites):
    host = (urlparse(endereco).hostname or "").removeprefix("www.")
    return any(host == site or host.endswith(f".{site}") for site in sites)


def _links_externos(soup, url):
    """Links do texto para outros sites, onde costuma estar o da inscrição: 'site -> https://banca...'."""
    ignorar = (*REDES, (urlparse(url).hostname or "").removeprefix("www."))
    links = {}
    for a in soup.find_all('a', href=True):
        nome, endereco = a.get_text(' ', strip=True), urljoin(url, a['href'])
        if nome and urlparse(endereco).scheme in ("http", "https") and not _e_do_site(endereco, ignorar):
            links.setdefault(endereco, nome[:80])
    return [f"{nome} -> {endereco}" for endereco, nome in list(links.items())[:MAX_LINKS]]


def extrair_texto_da_pagina(url):
    """
    Junta o texto da página da vaga com o do edital, quando há link direto para um PDF.
    No PCI Concursos os PDFs ficam atrás de um captcha e os links para fora são escondidos,
    então vale só o texto da notícia.
    """
    soup = BeautifulSoup(baixar(url).content, 'html.parser')

    for elemento in soup(["script", "style", "nav", "footer", "header", "iframe", "noscript"]):
        elemento.extract()

    texto = f"--- CONTEÚDO DA PÁGINA WEB ---\n{soup.get_text(separator=' ', strip=True)}"
    if links := _links_externos(soup, url):
        texto += "\n\n--- LINKS DA PÁGINA ---\n" + "\n".join(links)

    for a in soup.find_all('a', href=True):
        endereco = urljoin(url, a['href'])
        if urlparse(endereco).path.lower().endswith('.pdf'):
            texto_pdf = ler_pdf_na_memoria(endereco)
            if texto_pdf:
                texto += f"\n\n--- CONTEÚDO EXTRAÍDO DO EDITAL (PDF) ---\n{texto_pdf}"
            break  # o primeiro geralmente é o principal

    return " ".join(texto.split())
