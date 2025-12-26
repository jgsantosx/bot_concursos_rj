import google.generativeai as genai
import os
import json
import time
from dotenv import load_dotenv
from src.logger import registrar_log

load_dotenv()

# Configura a API
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))

def analisar_edital_com_ia(texto_edital, areas_interesse=[]):
    """
    Analisa o texto do edital usando o Gemini 1.5 Flash.
    Extrai: Salário, Datas (Início/Fim/Prova), Benefícios e Links.
    """
    
    # 1. Estrutura padrão de retorno (Fallback de segurança)
    retorno_padrao = {
        "tem_match_area": True, 
        "salario_valor": 0,
        "cargo_principal": "Análise Pendente",
        "inicio_inscricao": "Ver edital",
        "fim_inscricao": "Ver edital",
        "data_prova": "A definir",
        "beneficios": "Não informado (Ver edital)",
        "banca_organizadora": "Não identificada",
        "link_inscricao": None,
        "resumo": "Erro na análise da IA. Verifique o edital manualmente."
    }

    if not texto_edital:
        return retorno_padrao

    # 2. Configuração do Filtro
    texto_log_areas = "Geral"
    filtros_area = "Analise se a vaga é boa para qualquer candidato (Geral)."
    
    if areas_interesse:
        filtros_area = f"IMPORTANTE: O usuário busca APENAS vagas nestas áreas: {', '.join(areas_interesse)}. Se a vaga for de área totalmente diferente (ex: Médico vs TI), 'tem_match_area' deve ser false."
        texto_log_areas = str(areas_interesse)

    registrar_log(f"Iniciando análise IA. Filtro: {texto_log_areas}", "IA")

    # 3. Prompt Turbinado (Focado em Benefícios e Datas)
    prompt = f"""
    Você é um especialista em concursos públicos. Analise o texto abaixo (HTML/PDF).

    TEXTO:
    {texto_edital[:60000]} 

    TAREFA: Extrair dados estruturados.
    
    REGRAS DE EXTRAÇÃO:
    - Salário: Encontre o maior valor bruto (Vencimento + Gratificações fixas). Retorne float (ex: 5000.00).
    - Datas: Procure formato DD/MM. Identifique 'início', 'término' e 'prova'.
    - Benefícios: CAÇA AO TESOURO -> Procure por: 'Auxílio Alimentação', 'Refeição', 'Transporte', 'Saúde', 'Gratificação', 'Adicional'. Liste o que achar.
    - Link: Tente encontrar o site da banca (ex: www.fgv.br, www.cebraspe.org.br).
    - Match: {filtros_area}

    SAÍDA JSON (Obrigatória):
    {{
        "tem_match_area": true,
        "salario_valor": 0.00,
        "cargo_principal": "Nome do Cargo Principal",
        "inicio_inscricao": "dd/mm/aaaa",
        "fim_inscricao": "dd/mm/aaaa",
        "data_prova": "dd/mm/aaaa",
        "banca_organizadora": "Nome da Banca",
        "link_inscricao": "url_encontrada_ou_null",
        "beneficios": "Ex: VR R$ 600 + Plano de Saúde",
        "resumo": "Resumo atrativo de 2 linhas."
    }}
    """

    # Usamos o modelo 1.5 Flash que é rápido e barato (ideal para cota free)
    model = genai.GenerativeModel('gemini-flash-latest')

    # 4. Loop de Tentativas
    for tentativa in range(1, 4):
        try:
            # Solicita resposta JÁ em JSON (Feature nova do Gemini)
            response = model.generate_content(
                prompt, 
                generation_config={"response_mime_type": "application/json"}
            )
            
            if response.text:
                # Carrega o JSON
                dados = json.loads(response.text)
                
                # Pequena validação extra: Se benefícios vier vazio, coloca um texto padrão
                if not dados.get("beneficios"):
                    dados["beneficios"] = "Benefícios não citados explicitamente."
                
                registrar_log("Análise IA concluída com sucesso.", "IA")
                return dados

        except Exception as e:
            erro_msg = str(e)
            
            # Tratamento inteligente do erro 429 (Cota Excedida)
            if "429" in erro_msg or "Quota" in erro_msg or "ResourceExhausted" in erro_msg:
                tempo_espera = 15 # Aumentei um pouco para garantir
                print(f"⏳ Cota IA cheia (429). Tentativa {tentativa}/3. Aguardando {tempo_espera}s...")
                registrar_log(f"Cota 429. Aguardando {tempo_espera}s...", "AVISO")
                time.sleep(tempo_espera)
            else:
                print(f"⚠️ Erro IA (Tentativa {tentativa}): {e}")
                registrar_log(f"Erro IA: {e}", "ERRO")
                time.sleep(2)

    registrar_log("Falha total na IA após 3 tentativas.", "ERRO")
    return retorno_padrao