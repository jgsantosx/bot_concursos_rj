import google.generativeai as genai
import os
import json
import time
from dotenv import load_dotenv
from src.logger import registrar_log  # <--- VOLTOU: Importante para seu sistema

load_dotenv()

# Configura a API com a biblioteca oficial (Mais estável que requests puro)
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))

def analisar_edital_com_ia(texto_edital, areas_interesse=[]):
    """
    Analisa o texto do edital usando o Gemini 1.5 Flash.
    Extrai: Salário, Datas (Início/Fim/Prova), Benefícios e Links.
    """
    
    # 1. Estrutura padrão de retorno (Segurança caso tudo falhe)
    retorno_padrao = {
        "tem_match_area": True,  # Assume True para não perder vaga por erro
        "salario_valor": 0,
        "cargo_principal": "Análise Pendente",
        "inicio_inscricao": "Ver edital",
        "fim_inscricao": "Ver edital",
        "data_prova": "A definir",
        "beneficios": "Não informado",
        "banca_organizadora": "Não identificada",
        "link_inscricao": None,
        "resumo": "Erro na análise da IA. Verifique o edital manualmente."
    }

    if not texto_edital:
        return retorno_padrao

    # 2. Configuração do Filtro
    filtros_area = ""
    texto_log_areas = "Geral"
    if areas_interesse:
        filtros_area = f"IMPORTANTE: O usuário só quer vagas destas áreas: {', '.join(areas_interesse)}. Se não for compatível, 'tem_match_area' deve ser false."
        texto_log_areas = str(areas_interesse)

    # Loga que a IA vai começar a trabalhar
    registrar_log(f"Iniciando análise IA. Filtro: {texto_log_areas}", "IA")

    # 3. O Prompt Turbinado (Pede Datas e Benefícios)
    prompt = f"""
    Você é um especialista em concursos. Analise o texto extraído (HTML/PDF) abaixo.

    TEXTO:
    {texto_edital[:60000]} 

    TAREFA: Extrair dados em JSON estrito.
    
    REGRAS:
    - Salário: Maior valor base (float).
    - Datas: Formato DD/MM. Procure 'início das inscrições', 'término/fim', 'data da prova'.
    - Benefícios: Procure explicitamente por: Auxílio Alimentação, Refeição, Transporte, Saúde. Liste resumido.
    - Link: Procure link da banca (ex: fgv.br, cebraspe.org).
    - Match: {filtros_area}

    SAÍDA JSON (Respeite as chaves):
    {{
        "tem_match_area": true,
        "salario_valor": 0.00,
        "cargo_principal": "Nome Cargo",
        "inicio_inscricao": "dd/mm",
        "fim_inscricao": "dd/mm",
        "data_prova": "dd/mm",
        "banca_organizadora": "Nome Banca",
        "link_inscricao": "url_ou_null",
        "beneficios": "VR, VA, etc...",
        "resumo": "Resumo curto (max 3 linhas)."
    }}
    """

    model = genai.GenerativeModel('gemini-flash-latest')

    # 4. Loop de Tentativas (Teimosia Inteligente)
    for tentativa in range(1, 4):
        try:
            # Usando a biblioteca oficial (generation_config força JSON válido)
            response = model.generate_content(
                prompt, 
                generation_config={"response_mime_type": "application/json"}
            )
            
            if response.text:
                dados = json.loads(response.text)
                registrar_log("Análise IA concluída com sucesso.", "IA")
                return dados

        except Exception as e:
            erro_msg = str(e)
            # Se for erro de cota (429), espera mais
            if "429" in erro_msg or "Quota" in erro_msg:
                print(f"⏳ Cota IA excedida. Tentativa {tentativa}/3. Aguardando 10s...")
                registrar_log("Cota excedida (429). Aguardando...", "AVISO")
                time.sleep(10)
            else:
                print(f"⚠️ Erro IA (Tentativa {tentativa}): {e}")
                time.sleep(2)

    registrar_log("Falha total na IA após 3 tentativas.", "ERRO")
    return retorno_padrao