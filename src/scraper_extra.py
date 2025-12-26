import requests
from bs4 import BeautifulSoup
import logging
from src.logger import registrar_log

# URL do Concursos no Brasil (Filtro RJ)
URL_ALVO = "https://concursosnobrasil.com.br/concursos/rj/"

def buscar_vagas_extra():
    """
    Busca vagas no site 'Concursos no Brasil' (Fonte Secundária).
    """
    lista_vagas = []
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }

    try:
        logging.info(f"🔎 Visitando fonte extra: {URL_ALVO}")
        response = requests.get(URL_ALVO, headers=headers, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')

        # Pega todos os links da área principal
        links = soup.find_all('a')

        for link in links:
            titulo = link.get_text().strip()
            href = link.get('href')

            # 1. Validação Básica
            if not titulo or not href:
                continue
            
            # 2. Normalização de Link (Resolve links relativos)
            if href.startswith("/"):
                href = f"https://concursosnobrasil.com.br{href}"

            # 3. FILTROS RIGOROSOS (O segredo está aqui)
            # Ignora menus, redes sociais e links genéricos
            termos_banidos = [
                "facebook", "whatsapp", "twitter", "linkedin",
                "politica", "contato", "previstos", "anteriores",
                "questoes", "provas", "novos", "abertos", "fundamental"
            ]
            
            if any(termo in href.lower() for termo in termos_banidos):
                continue
            
            # Títulos muito curtos geralmente são menus (ex: "RJ", "Sudeste")
            if len(titulo) < 15: 
                continue

            # 4. Confirmação Final
            # O link DEVE conter "concurso" e NÃO ser a página principal
            if "concurso" in href.lower() and href != URL_ALVO:
                
                lista_vagas.append({
                    'titulo': titulo,
                    'link': href,
                    'fonte': 'ConcursosBrasil'
                })

        logging.info(f"✅ Fonte Extra: {len(lista_vagas)} vagas encontradas.")
        return lista_vagas

    except Exception as e:
        erro = f"Erro no Scraper Extra: {e}"
        print(f"❌ {erro}")
        registrar_log(erro, "ERRO SCRAPER EXTRA")
        return []