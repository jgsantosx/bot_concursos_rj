import requests
from bs4 import BeautifulSoup
import urllib3
import time
from urllib.parse import urljoin # Importante para corrigir links quebrados
from config.settings import URL_ALVO, PALAVRAS_CHAVE, IGNORAR
from src.logger import registrar_log 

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
        
        # Encontra todos os links
        for link in soup.find_all('a'):
            texto_link = link.get_text().strip()
            href = link.get('href')
            
            # Pula links vazios ou âncoras (#)
            if not href or href.startswith('#') or "javascript" in href:
                continue

            # CORREÇÃO 1: Garante que o link é completo (http...)
            # Se o site der link relativo (/vaga/1), isso aqui conserta:
            full_link = urljoin(URL_ALVO, href)

            # Filtro de Local e Palavras-chave
            texto_lower = texto_link.lower()
            
            # Lógica de filtro
            if "rj" in texto_lower or "rio de janeiro" in texto_lower:
                eh_interessante = any(k.lower() in texto_lower for k in PALAVRAS_CHAVE)
                eh_ignorado = any(i.lower() in texto_lower for i in IGNORAR)
                
                if eh_interessante and not eh_ignorado:
                    oportunidades.append({
                        "titulo": texto_link,
                        "link": full_link # Usa o link corrigido
                    })
                    
    except Exception as e:
        msg = f"Erro na conexão com o site principal: {e}"
        print(msg)
        registrar_log(msg, "ERRO")
        
    return oportunidades

def extrair_texto_da_pagina(url):
    """
    Acessa a página do edital e extrai o texto LIMPO para a IA.
    """
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    try:
        time.sleep(1) # Respeito ao servidor
        
        response = requests.get(url, headers=headers, verify=False, timeout=15)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # CORREÇÃO 2: Limpeza PROFUNDA para ajudar a IA
        # Remove scripts, estilos, menus de navegação e rodapés
        for elemento_inutil in soup(["script", "style", "nav", "footer", "header", "iframe", "noscript"]):
            elemento_inutil.extract() # Arranca do HTML

        # Pega o texto limpo
        texto_limpo = soup.get_text(separator=' ', strip=True)
        
        # Remove excesso de espaços em branco (reduz custo de tokens)
        texto_limpo = " ".join(texto_limpo.split())
        
        return texto_limpo
            
    except Exception as e:
        print(f"Erro ao ler página {url}: {e}")
        return ""