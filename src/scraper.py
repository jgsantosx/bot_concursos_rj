import requests
from bs4 import BeautifulSoup
import urllib3
import time
import io # Biblioteca para lidar com arquivos na memória RAM
from urllib.parse import urljoin
from config.settings import URL_ALVO, PALAVRAS_CHAVE, IGNORAR
from src.logger import registrar_log 

# Tenta importar o pdfplumber (Se der erro, avisa mas não trava o bot)
try:
    import pdfplumber
    PDF_ATIVO = True
except ImportError:
    PDF_ATIVO = False
    print("⚠️ AVISO: 'pdfplumber' não encontrado. O bot lerá apenas HTML.")

# Desabilita avisos de segurança (SSL)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def buscar_vagas():
    """Busca a lista geral de concursos na página principal"""
    print(">>> Iniciando scraper...")
    oportunidades = []
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }

    try:
        response = requests.get(URL_ALVO, headers=headers, verify=False, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        for link in soup.find_all('a'):
            texto_link = link.get_text().strip()
            href = link.get('href')
            
            if not href or href.startswith('#') or "javascript" in href:
                continue

            full_link = urljoin(URL_ALVO, href)
            texto_lower = texto_link.lower()
            
            if "rj" in texto_lower or "rio de janeiro" in texto_lower:
                eh_interessante = any(k.lower() in texto_lower for k in PALAVRAS_CHAVE)
                eh_ignorado = any(i.lower() in texto_lower for i in IGNORAR)
                
                if eh_interessante and not eh_ignorado:
                    oportunidades.append({
                        "titulo": texto_link,
                        "link": full_link
                    })
                    
    except Exception as e:
        msg = f"Erro na conexão com o site principal: {e}"
        print(msg)
        registrar_log(msg, "ERRO")
        
    return oportunidades

def ler_pdf_na_memoria(url_pdf):
    """
    Baixa o PDF na memória RAM e extrai o texto.
    Lê apenas as 5 primeiras páginas para economizar tempo.
    """
    if not PDF_ATIVO:
        return ""

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/110.0.0.0 Safari/537.36'
    }
    
    try:
        # print(f"      📄 Baixando PDF para leitura: {url_pdf[-20:]}...") # Debug opcional
        response = requests.get(url_pdf, headers=headers, verify=False, timeout=15)
        
        if response.status_code == 200:
            texto_extraido = ""
            # Abre o arquivo direto da memória (sem salvar no HD)
            with pdfplumber.open(io.BytesIO(response.content)) as pdf:
                # Limite de páginas para não travar o bot em editais gigantes
                total_paginas = min(len(pdf.pages), 12)
                
                for i in range(total_paginas):
                    page = pdf.pages[i]
                    texto_page = page.extract_text()
                    if texto_page:
                        texto_extraido += f"\n--- Pág {i+1} ---\n{texto_page}"
            
            return texto_extraido
        else:
            print(f"      ⚠️ Erro download PDF: Status {response.status_code}")
            
    except Exception as e:
        print(f"      ⚠️ Falha ao processar PDF: {e}")
    
    return ""

def extrair_texto_da_pagina(url):
    """
    Acessa a página, pega o HTML, procura PDF, lê o PDF e junta tudo num texto só.
    Retorna apenas uma STRING (texto completo).
    """
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    texto_final = ""

    try:
        time.sleep(1) 
        response = requests.get(url, headers=headers, verify=False, timeout=15)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 1. Extrai texto do HTML (Resumo da página)
        # Remove lixo antes
        for elemento in soup(["script", "style", "nav", "footer", "header", "iframe", "noscript"]):
            elemento.extract()

        texto_html = soup.get_text(separator=' ', strip=True)
        texto_final += f"--- CONTEÚDO DA PÁGINA WEB ---\n{texto_html}\n"

        # 2. Caça ao Tesouro: Procurar links de PDF (Editais)
        link_edital = None
        
        # Varre todos os links da página
        for a in soup.find_all('a', href=True):
            href = a['href']
            full_href = urljoin(url, href)
            texto_link = a.get_text().lower()
            
            # Critérios para achar o edital:
            # Tem ".pdf" no link OU tem a palavra "edital" no texto do botão
            eh_pdf = ".pdf" in full_href.lower()
            parece_edital = "edital" in texto_link or "abertura" in texto_link or "completo" in texto_link
            
            if eh_pdf or (parece_edital and eh_pdf):
                link_edital = full_href
                break # Achou o primeiro, para (geralmente é o principal)

        # 3. Se achou PDF, lê o conteúdo
        if link_edital:
            print(f"      📄 Edital encontrado! Extraindo dados para a IA...")
            texto_pdf = ler_pdf_na_memoria(link_edital)
            if texto_pdf:
                texto_final += f"\n\n--- CONTEÚDO EXTRAÍDO DO EDITAL (PDF) ---\n{texto_pdf}"
            else:
                texto_final += "\n(PDF detectado mas não foi possível ler)"
        
        # Limpa espaços extras
        return " ".join(texto_final.split())
            
    except Exception as e:
        print(f"Erro ao ler página {url}: {e}")
        return ""