import json
import os

ARQUIVO_HISTORICO = "vagas_enviadas.json"

def carregar_historico():
    """Lê o arquivo de histórico e retorna uma lista de links já enviados"""
    if not os.path.exists(ARQUIVO_HISTORICO):
        return []
    
    try:
        with open(ARQUIVO_HISTORICO, "r") as f:
            return json.load(f)
    except:
        return []

def salvar_no_historico(novo_link):
    """Adiciona um novo link à lista de enviados"""
    lista = carregar_historico()
    
    if novo_link not in lista:
        lista.append(novo_link)
        
    with open(ARQUIVO_HISTORICO, "w") as f:
        json.dump(lista, f)