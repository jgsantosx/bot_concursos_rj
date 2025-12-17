import os
from datetime import datetime

# Define onde o log será guardado
DIRETORIO_LOGS = "logs"
FICHEIRO_LOG = os.path.join(DIRETORIO_LOGS, "bot_log.txt")

# Cria a pasta logs se não existir
if not os.path.exists(DIRETORIO_LOGS):
    os.makedirs(DIRETORIO_LOGS)

def registrar_log(mensagem, tipo="INFO"):
    """
    Guarda uma mensagem no ficheiro de log com data e hora.
    """
    data_hora = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
    linha_formatada = f"[{data_hora}] [{tipo}] {mensagem}\n"
    
    # Imprime no terminal para você ver
    print(f"📝 {tipo}: {mensagem}")
    
    try:
        with open(FICHEIRO_LOG, "a", encoding="utf-8") as f:
            f.write(linha_formatada)
    except Exception as e:
        print(f"Erro crítico ao gravar log: {e}")