import os
import json
import time
import requests
import urllib3
from dotenv import load_dotenv
from src.logger import registrar_log

load_dotenv()
CHAVE = os.getenv("GEMINI_API_KEY")
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def analisar_edital_com_ia(texto_do_site, areas_interesse=None):
    """
    Analisa o edital buscando salário, áreas, DATAS, BENEFÍCIOS e LINK DE INSCRIÇÃO.
    """
    # Estrutura padrão de retorno em caso de erro (para não quebrar o bot)
    erro_padrao = {
        "salario_valor": 0, 
        "resumo": "Erro: Sem análise IA", 
        "tem_match_area": False,
        "beneficios": "Não analisado",
        "link_inscricao": None
    }

    if not CHAVE:
        erro_padrao["resumo"] = "Erro: Sem chave API"
        return erro_padrao

    # Configuração do filtro de áreas
    filtro_ativado = False
    texto_areas = "Qualquer área"
    if areas_interesse and len(areas_interesse) > 0:
        filtro_ativado = True
        texto_areas = ", ".join(areas_interesse)

    registrar_log(f"IA analisando. Filtro: {texto_areas}", "IA")

    # --- CORREÇÃO DO NOME DO MODELO ---
    # Este é o nome oficial que funciona. Não altere.
    NOME_MODELO = "gemini-flash-latest" 
    
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{NOME_MODELO}:generateContent?key={CHAVE}"

    # --- PROMPT ---
    prompt_texto = f"""
    Atue como um recrutador experiente. Analise o texto da vaga abaixo.
    
    1. FILTRO DE ÁREA: O cliente quer apenas: [{texto_areas}].
       - Se for "Qualquer área", match = true.
       - Se houver lista, a vaga TEM que ser relacionada para match = true.
    
    2. EXTRAÇÃO DE DADOS (Seja preciso):
       - Salário: O maior valor base encontrado (float).
       - Data da Prova: Procure por "prova objetiva", "data da avaliação". (DD/MM/AAAA).
       - Fim da Inscrição: Procure por "até", "término". (DD/MM/AAAA).
       - BENEFÍCIOS: Procure por auxílio alimentação, refeição, saúde, transporte. Liste resumidamente.
       - LINK INSCRIÇÃO: Procure URLs explícitas de bancas (ex: fgv.br, cebraspe.org). Se não achar, null.
    
    Retorne APENAS este JSON:
    {{
        "salario_valor": 0.00,
        "resumo": "Resumo atrativo em 150 caracteres",
        "tem_match_area": true,
        "data_prova": "DD/MM/AAAA",
        "fim_inscricao": "DD/MM/AAAA",
        "beneficios": "VR, VA, Saúde...",
        "link_inscricao": "https://..."
    }}
    
    Texto da vaga:
    """ + texto_do_site[:10000] 

    payload = {
        "contents": [{"parts": [{"text": prompt_texto}]}],
        "generationConfig": {"response_mime_type": "application/json"}
    }

    # Lógica de Retry (Teimosia Inteligente)
    for tentativa in range(1, 4):
        try:
            response = requests.post(url, json=payload, verify=False, timeout=30)
            
            if response.status_code == 200:
                resultado_json = response.json()
                if 'candidates' in resultado_json and resultado_json['candidates']:
                    texto_resposta = resultado_json['candidates'][0]['content']['parts'][0]['text']
                    
                    # Limpeza do JSON
                    texto_resposta = texto_resposta.replace("```json", "").replace("```", "").strip()
                    dados = json.loads(texto_resposta)
                    
                    # Garante campos obrigatórios
                    if "tem_match_area" not in dados: dados["tem_match_area"] = True
                    if "salario_valor" not in dados: dados["salario_valor"] = 0
                    
                    return dados
            
            elif response.status_code == 404:
                print(f"❌ ERRO 404: O modelo '{NOME_MODELO}' não existe ou a chave API está errada.")
                return erro_padrao
            
            elif response.status_code == 429:
                print(f"⏳ Cota excedida. Aguardando 10s...")
                time.sleep(10)
                continue

            else:
                print(f"⚠️ Erro API: {response.status_code}")
                time.sleep(2)

        except Exception as e:
            print(f"⚠️ Erro conexão: {e}")
            time.sleep(2)
    
    return erro_padrao