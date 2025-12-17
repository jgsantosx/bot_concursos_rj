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
    Analisa o edital buscando salário, áreas e DATAS IMPORTANTES.
    """
    if not CHAVE:
        # Retorna match_area False por segurança se não tiver chave
        return {"salario_valor": 0, "resumo": "Erro: Sem chave API", "tem_match_area": False}

    # Configuração do filtro de áreas
    filtro_ativado = False
    texto_areas = "Qualquer área"
    if areas_interesse and len(areas_interesse) > 0:
        filtro_ativado = True
        texto_areas = ", ".join(areas_interesse)

    registrar_log(f"IA analisando. Filtro: {texto_areas}", "IA")

    # Mudei para o modelo 1.5 Flash (Mais rápido e barato/gratuito)
    NOME_MODELO = "gemini-flash-latest" 
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{NOME_MODELO}:generateContent?key={CHAVE}"

    # --- PROMPT ---
    prompt_texto = f"""
    Atue como um recrutador. Analise o texto da vaga.
    
    1. FILTRO DE ÁREA: O cliente quer apenas: [{texto_areas}].
       - Se for "Qualquer área", match = true.
       - Se houver lista, a vaga tem que ser relacionada a ela para match = true.
    
    2. EXTRAÇÃO DE DADOS:
       - Salário: O maior valor base encontrado (float).
       - Data da Prova: Procure por "prova objetiva", "data da avaliação". Formato: DD/MM/AAAA (ou "A definir").
       - Fim da Inscrição: Procure por "até", "término", "fim das inscrições". Formato: DD/MM/AAAA.
    
    Retorne JSON:
    {{
        "salario_valor": 0.00,
        "resumo": "Resumo em 100 chars",
        "nivel": "Médio/Superior/Técnico",
        "tem_match_area": true/false,
        "data_prova": "DD/MM/AAAA",
        "fim_inscricao": "DD/MM/AAAA"
    }}
    
    Texto da vaga:
    """ + texto_do_site[:12000] # Limite de caracteres para não travar

    payload = {
        "contents": [{"parts": [{"text": prompt_texto}]}],
        "generationConfig": {"response_mime_type": "application/json"}
    }

    # Lógica de Retry (Teimosia)
    max_tentativas = 3
    for tentativa in range(1, max_tentativas + 1):
        try:
            response = requests.post(url, json=payload, verify=False, timeout=30)
            
            if response.status_code == 200:
                resultado_json = response.json()
                if 'candidates' in resultado_json and resultado_json['candidates']:
                    texto_resposta = resultado_json['candidates'][0]['content']['parts'][0]['text']
                    
                    # Limpeza extra para garantir que o JSON funcione
                    texto_resposta = texto_resposta.replace("```json", "").replace("```", "").strip()
                    
                    dados = json.loads(texto_resposta)
                    
                    # Garante que as chaves novas existem
                    if "tem_match_area" not in dados: dados["tem_match_area"] = True
                    if "data_prova" not in dados: dados["data_prova"] = "Não informada"
                    if "fim_inscricao" not in dados: dados["fim_inscricao"] = "Ver edital"
                        
                    return dados
                else:
                    return {"salario_valor": 0, "resumo": "Sem resposta IA", "tem_match_area": False}

            elif response.status_code == 429:
                print(f"      ⛔ Cota Excedida (429). Tentativa {tentativa}. Aguardando 40s...")
                time.sleep(40)
                continue # Tenta de novo

            else:
                registrar_log(f"Erro API Google ({response.status_code})", "ERRO")
                # Se der erro 500 (servidor do Google), espera um pouco antes de desistir
                time.sleep(2)
                return {"salario_valor": 0, "resumo": f"Erro API {response.status_code}", "tem_match_area": False}

        except Exception as e:
            # ERRO CORRIGIDO: Agora mostramos qual foi o erro de conexão
            print(f"      ⚠️ Erro de Conexão: {e}")
            time.sleep(5)
    
    return {"salario_valor": 0, "resumo": "Falha conexão", "tem_match_area": False}